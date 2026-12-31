"""FastMCP server exposing CrossGraph query tools."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from crossgraph.config import CrossGraphConfig, load_config
from crossgraph.diagram import export_blast, export_impact, normalize_export_format
from crossgraph.http_auth import (
    api_token_middleware,
    configured_api_tokens,
    extract_operator_token,
    prepare_http_auth,
    token_matches,
    webhook_secret,
)
from crossgraph.query import QueryService
from crossgraph.query.compact import (
    format_blast_radius,
    format_flow,
    format_impact,
    format_list_boundaries,
    format_list_repos,
    format_orphans,
    format_search_symbols,
    format_symbol_context,
    format_trace,
)
from crossgraph.scanner import reindex_workspace
from crossgraph.store import GraphStore, open_store

mcp = FastMCP(
    name="CrossGraph",
    instructions=(
        "CrossGraph is a multi-repo code and system graph. Use list_repos, "
        "search_symbols, get_symbol_context, list_boundaries, trace_cross_repo, "
        "and blast_radius to explore services, HTTP APIs, databases, Kafka, RabbitMQ, "
        "NATS, SQS, SNS, gRPC, GraphQL, OpenAPI, schema migrations, Kubernetes / Helm / Compose wiring, "
        "BPMN / DMN workflows, published library artifacts, SOAP / WSDL operations, "
        "Avro / JSON Schema / XSD contracts, Redis keys, MongoDB collections, "
        "Elasticsearch indices, S3 buckets, and optional SCIP compiler symbols. "
        "For agent workflows, prefer impact_of_diff, find_orphan_boundaries, and explain_flow. "
        "Pass format=mermaid or format=html on blast_radius or impact_of_diff, or call "
        "export_diagram, to get a repository-grouped flowchart of the affected subgraph. "
        "Tool results are compact and token-budgeted (default 4000). Pass token_budget to raise "
        "or lower the limit. When truncated is true, omitted counts and hint say how to get more. "
        "Cross-repo edges include confidence, matching rule, and summarized evidence; "
        "pass include_evidence=true for full file/line evidence."
    ),
)

_STORE: GraphStore | None = None
_QUERIES: QueryService | None = None
_CONFIG: CrossGraphConfig | None = None
_CONFIG_PATH: Path | None = None
_WORKSPACE: Path | None = None
_DB_URL: str | None = None
_READONLY = False
_REINDEX_LOCK = asyncio.Lock()


def configure_store(db_url: str, *, readonly: bool = False) -> GraphStore:
    global _STORE, _QUERIES, _DB_URL, _READONLY
    if _STORE is not None:
        _STORE.close()
    _DB_URL = db_url
    _READONLY = readonly
    _STORE = open_store(db_url, readonly=readonly)
    _QUERIES = QueryService(_STORE)
    return _STORE


def configure_runtime(
    *,
    db_url: str,
    readonly: bool = False,
    config: CrossGraphConfig | None = None,
    config_path: Path | None = None,
    workspace: Path | None = None,
) -> GraphStore:
    global _CONFIG, _CONFIG_PATH, _WORKSPACE
    _CONFIG = config
    _CONFIG_PATH = config_path
    _WORKSPACE = workspace
    return configure_store(db_url, readonly=readonly)


def get_queries() -> QueryService:
    if _QUERIES is None:
        db_url = (
            os.environ.get("CROSSGRAPH_DB_URL")
            or os.environ.get("CROSSGRAPH_DATABASE_URL")
            or "sqlite:///./.crossgraph/graph.db"
        )
        readonly = os.environ.get("CROSSGRAPH_READONLY", "").lower() in {"1", "true", "yes"}
        configure_store(db_url, readonly=readonly)
    if _QUERIES is None:
        raise RuntimeError("query service is not configured")
    return _QUERIES


def _webhook_secret() -> str:
    return webhook_secret()


def _secure_equals(left: str, right: str) -> bool:
    if len(left) != len(right):
        return False
    return hmac.compare_digest(left, right)


def _readonly_response() -> JSONResponse:
    return JSONResponse(
        {
            "status": "error",
            "detail": "CrossGraph server is in read-only mode; /reindex, /import-scip, and /webhooks/git are disabled.",
        },
        status_code=403,
    )


def _unauthorized(detail: str = "Invalid or missing webhook credentials.") -> JSONResponse:
    return JSONResponse({"status": "error", "detail": detail}, status_code=401)


def _check_reindex_auth(request: Request) -> JSONResponse | None:
    tokens = configured_api_tokens()
    secret = _webhook_secret()
    if not tokens and not secret:
        return None
    provided = extract_operator_token(request)
    if tokens and provided and token_matches(provided, tokens):
        return None
    if secret and provided and _secure_equals(provided, secret):
        return None
    return _unauthorized("Missing or invalid bearer token for /reindex.")


def _verify_github_signature(body: bytes, request: Request) -> JSONResponse | None:
    secret = _webhook_secret()
    if not secret:
        return None
    header = request.headers.get("x-hub-signature-256") or ""
    if not header.startswith("sha256="):
        return _unauthorized("Missing X-Hub-Signature-256 header.")
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    provided = header.removeprefix("sha256=")
    if not _secure_equals(provided, expected):
        return _unauthorized("Invalid GitHub webhook signature.")
    return None


def _verify_gitlab_token(request: Request) -> JSONResponse | None:
    secret = _webhook_secret()
    if not secret:
        return None
    token = request.headers.get("x-gitlab-token") or ""
    if not token or not _secure_equals(token, secret):
        return _unauthorized("Invalid GitLab webhook token.")
    return None


def _runtime_config() -> CrossGraphConfig:
    if _CONFIG is not None:
        return _CONFIG
    return load_config(config_path=_CONFIG_PATH, workspace=_WORKSPACE)


def _match_configured_repo(payload: dict[str, Any], config: CrossGraphConfig) -> str | None:
    candidates: set[str] = set()
    repository = payload.get("repository") or {}
    project = payload.get("project") or {}
    for source in (repository, project, payload):
        if not isinstance(source, dict):
            continue
        for key in ("name", "path", "full_name", "path_with_namespace", "git_http_url", "ssh_url"):
            value = source.get(key)
            if isinstance(value, str) and value:
                candidates.add(value)
                candidates.add(value.rstrip("/").split("/")[-1].removesuffix(".git"))
    for repo in config.repos:
        names = {repo.name, repo.path.name}
        if names & candidates:
            return repo.name
    return None


async def _run_reindex(*, repos: list[str] | None, full: bool) -> dict[str, Any]:
    config = _runtime_config()
    db_url = _DB_URL or config.resolved_db_url()
    async with _REINDEX_LOCK:
        outcome = await asyncio.to_thread(
            reindex_workspace,
            config=config,
            db_url=db_url,
            full=full,
            repos=repos,
        )
        outcome.store.close()
        if _STORE is not None:
            # Recreate query wrapper so later reads observe committed scan results.
            get_queries()
        return {
            "status": "ok",
            "nodes": len(outcome.graph.nodes),
            "edges": len(outcome.graph.edges),
            **outcome.stats.to_dict(),
        }


@mcp.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


@mcp.custom_route("/ready", methods=["GET"])
async def ready(_request: Request) -> JSONResponse:
    try:
        repos = get_queries().list_repos()
        return JSONResponse({"status": "ready", "repos": len(repos)})
    except Exception as exc:  # pragma: no cover - defensive health path
        return JSONResponse({"status": "error", "detail": str(exc)}, status_code=503)


@mcp.custom_route("/reindex", methods=["POST"])
async def reindex(request: Request) -> JSONResponse:
    if _READONLY or (_STORE is not None and _STORE.readonly):
        return _readonly_response()
    auth_error = _check_reindex_auth(request)
    if auth_error is not None:
        return auth_error
    payload: dict[str, Any] = {}
    raw = await request.body()
    if raw:
        try:
            loaded = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"status": "error", "detail": "Invalid JSON body."}, status_code=400)
        if isinstance(loaded, dict):
            payload = loaded
    repos = payload.get("repos")
    if repos is not None and not (
        isinstance(repos, list) and all(isinstance(item, str) for item in repos)
    ):
        return JSONResponse(
            {"status": "error", "detail": "repos must be a list of repository names."},
            status_code=400,
        )
    full = bool(payload.get("full") or False)
    try:
        result = await _run_reindex(repos=repos, full=full)
    except ValueError as exc:
        return JSONResponse({"status": "error", "detail": str(exc)}, status_code=400)
    return JSONResponse(result)


@mcp.custom_route("/import-scip", methods=["POST"])
async def import_scip_route(request: Request) -> JSONResponse:
    if _READONLY or (_STORE is not None and _STORE.readonly):
        return _readonly_response()
    auth_error = _check_reindex_auth(request)
    if auth_error is not None:
        return auth_error
    raw = await request.body()
    payload: dict[str, Any] = {}
    if raw:
        try:
            loaded = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"status": "error", "detail": "Invalid JSON body."}, status_code=400)
        if isinstance(loaded, dict):
            payload = loaded
    from crossgraph.scip.importer import import_configured_scip, import_scip_path

    config = _runtime_config()
    db_url = _DB_URL or config.resolved_db_url()
    store = open_store(db_url, readonly=False)
    try:
        path = payload.get("path")
        repo = payload.get("repo")
        if path:
            results = import_scip_path(
                store,
                str(path),
                repo_name=str(repo) if repo else None,
                config=config,
            )
        else:
            repos = payload.get("repos")
            selected = repos if isinstance(repos, list) else None
            results = import_configured_scip(store, config, repos=selected)
        if _STORE is not None:
            get_queries()
        return JSONResponse(
            {
                "status": "ok",
                "imported": [item.to_dict() for item in results],
                "nodes": len(store.list_nodes()),
                "edges": len(store.list_edges()),
            }
        )
    except (FileNotFoundError, ValueError) as exc:
        return JSONResponse({"status": "error", "detail": str(exc)}, status_code=400)
    finally:
        store.close()


@mcp.custom_route("/webhooks/git", methods=["POST"])
async def git_webhook(request: Request) -> JSONResponse:
    if _READONLY or (_STORE is not None and _STORE.readonly):
        return _readonly_response()
    body = await request.body()
    github_event = request.headers.get("x-github-event")
    gitlab_event = request.headers.get("x-gitlab-event")
    if github_event:
        auth_error = _verify_github_signature(body, request)
        if auth_error is not None:
            return auth_error
        if github_event.lower() == "ping":
            return JSONResponse({"status": "ok", "detail": "pong"})
        if github_event.lower() != "push":
            return JSONResponse({"status": "ignored", "detail": f"Unhandled GitHub event {github_event}."})
    elif gitlab_event:
        auth_error = _verify_gitlab_token(request)
        if auth_error is not None:
            return auth_error
        if gitlab_event.lower() not in {"push hook", "push"}:
            return JSONResponse({"status": "ignored", "detail": f"Unhandled GitLab event {gitlab_event}."})
    else:
        secret = _webhook_secret()
        if secret:
            # Allow a generic caller that presents the shared secret.
            auth_error = _check_reindex_auth(request)
            if auth_error is not None:
                return auth_error
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JSONResponse({"status": "error", "detail": "Invalid JSON body."}, status_code=400)
    if not isinstance(payload, dict):
        return JSONResponse({"status": "error", "detail": "Webhook payload must be a JSON object."}, status_code=400)
    config = _runtime_config()
    repo_name = _match_configured_repo(payload, config)
    if repo_name is None:
        return JSONResponse(
            {"status": "ignored", "detail": "Pushed repository does not match crossgraph.yaml."}
        )
    result = await _run_reindex(repos=[repo_name], full=False)
    result["repo"] = repo_name
    return JSONResponse(result)


@mcp.tool
def list_repos(token_budget: int | None = None) -> dict[str, Any]:
    """List indexed repositories with file and symbol counts."""
    return format_list_repos(get_queries().list_repos(), token_budget=token_budget)


@mcp.tool
def search_symbols(
    query: str,
    kind: str | None = None,
    repo: str | None = None,
    limit: int = 25,
    token_budget: int | None = None,
) -> dict[str, Any]:
    """Search symbols and related graph nodes by name, path, or identifier."""
    return format_search_symbols(
        get_queries().search_symbols(query, kind=kind, repo=repo, limit=limit),
        token_budget=token_budget,
    )


@mcp.tool
def get_symbol_context(
    name_or_id: str,
    token_budget: int | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """Return a symbol or node with its file, neighbors, and incident edges."""
    return format_symbol_context(
        get_queries().get_symbol_context(name_or_id),
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


@mcp.tool
def list_boundaries(
    kind: str | None = None,
    token_budget: int | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """List HTTP, OpenAPI, SQL, Kafka, RabbitMQ, NATS, SQS, SNS, gRPC, GraphQL, Kubernetes, infra, BPMN, DMN, artifact, SOAP, schema, Redis, MongoDB, Elasticsearch, S3, and SCIP boundary nodes and their edges."""
    return format_list_boundaries(
        get_queries().list_boundaries(kind=kind),
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


@mcp.tool
def trace_cross_repo(
    name_or_id: str,
    depth: int = 6,
    token_budget: int | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """Trace deterministic cross-repo hops from a symbol, endpoint, table, topic, subject, queue, gRPC method, GraphQL operation, BPMN process, DMN decision, infra service, artifact, SOAP operation, schema type, Redis key, MongoDB collection, Elasticsearch index, S3 bucket, or SCIP symbol."""
    return format_trace(
        get_queries().trace_cross_repo(name_or_id, depth=depth),
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


@mcp.tool
def blast_radius(
    name_or_id: str,
    depth: int = 5,
    token_budget: int | None = None,
    include_evidence: bool = False,
    format: str = "json",
    max_items: int = 25,
) -> dict[str, Any]:
    """Compute the cross-repo blast radius of a symbol, endpoint, table, topic, subject, queue, gRPC method, GraphQL operation, BPMN process, DMN decision, infra service, artifact, SOAP operation, schema type, Redis key, MongoDB collection, Elasticsearch index, S3 bucket, or SCIP symbol. Pass format=mermaid or format=html to export the affected subgraph as a diagram."""
    try:
        export_fmt = normalize_export_format(format)
    except ValueError as exc:
        return {"error": str(exc)}
    payload = get_queries().blast_radius(name_or_id, depth=depth)
    if export_fmt == "json":
        return format_blast_radius(
            payload,
            token_budget=token_budget,
            include_evidence=include_evidence,
        )
    return export_blast(
        payload,
        fmt=export_fmt,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


@mcp.tool
def impact_of_diff(
    repo: str,
    diff: str | None = None,
    changed_files: list[str] | None = None,
    git_ref: str | None = None,
    max_depth: int = 3,
    token_budget: int | None = None,
    format: str = "json",
    max_items: int = 25,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """Compute the cross-repo blast radius of a git diff, changed file list, or git ref. Pass format=mermaid or format=html to export the affected subgraph as a diagram."""
    try:
        export_fmt = normalize_export_format(format)
    except ValueError as exc:
        return {"error": str(exc)}
    queries = get_queries()
    payload = queries.impact_of_diff(
        repo,
        diff=diff,
        changed_files=changed_files,
        git_ref=git_ref,
        max_depth=max_depth,
    )
    if export_fmt == "json":
        return format_impact(payload, token_budget=token_budget)
    return export_impact(
        queries.store,
        payload,
        fmt=export_fmt,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


@mcp.tool
def export_diagram(
    name_or_id: str | None = None,
    repo: str | None = None,
    diff: str | None = None,
    changed_files: list[str] | None = None,
    git_ref: str | None = None,
    depth: int = 5,
    max_depth: int = 3,
    format: str = "mermaid",
    max_items: int = 25,
    token_budget: int | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """Export a blast-radius subgraph around a node, or an impact-diff subgraph, as Mermaid text or HTML."""
    try:
        export_fmt = normalize_export_format(format, default="mermaid")
    except ValueError as exc:
        return {"error": str(exc)}
    if export_fmt == "json":
        return {"error": "export_diagram format must be mermaid or html"}
    queries = get_queries()
    if name_or_id:
        return export_blast(
            queries.blast_radius(name_or_id, depth=depth),
            fmt=export_fmt,
            max_items=max_items,
            token_budget=token_budget,
            include_evidence=include_evidence,
        )
    if not repo:
        return {"error": "Provide name_or_id for a node subgraph, or repo plus diff, changed_files, or git_ref"}
    return export_impact(
        queries.store,
        queries.impact_of_diff(
            repo,
            diff=diff,
            changed_files=changed_files,
            git_ref=git_ref,
            max_depth=max_depth,
        ),
        fmt=export_fmt,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


@mcp.tool
def find_orphan_boundaries(
    repo: str | None = None,
    kinds: list[str] | None = None,
    token_budget: int | None = None,
) -> dict[str, Any]:
    """Find dangling topics, unresolved clients, unused datastores, unimplemented workflow tasks, and unused schemas."""
    return format_orphans(
        get_queries().find_orphan_boundaries(repo=repo, kinds=kinds),
        token_budget=token_budget,
    )


@mcp.tool
def explain_flow(
    start: str,
    target: str | None = None,
    direction: str = "downstream",
    max_depth: int = 5,
    token_budget: int | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """Trace an end-to-end cross-repo flow and return hops, a Mermaid diagram, and a narrative."""
    return format_flow(
        get_queries().explain_flow(
            start,
            target=target,
            direction=direction,
            max_depth=max_depth,
        ),
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


def create_http_app(*, transport: str = "http"):
    """Return the Starlette app with shared API-token middleware attached."""
    normalized = "sse" if transport.lower() == "sse" else "http"
    return mcp.http_app(transport=normalized, middleware=api_token_middleware())


def run_server(
    *,
    db_url: str,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
    readonly: bool = False,
    config: CrossGraphConfig | None = None,
    config_path: Path | None = None,
    workspace: Path | None = None,
    allow_unauthenticated: bool = False,
    ui_enabled: bool = True,
) -> None:
    from crossgraph.ui.views import configure_ui, resolve_ui_enabled

    configure_runtime(
        db_url=db_url,
        readonly=readonly,
        config=config,
        config_path=config_path,
        workspace=workspace,
    )
    configure_ui(
        resolve_ui_enabled(
            cli_no_ui=not ui_enabled,
            config_enabled=config.ui_enabled if config is not None else None,
        )
    )
    normalized = transport.lower()
    if normalized in {"http", "streamable-http", "streamable_http", "sse"}:
        prepare_http_auth(
            host=host,
            allow_unauthenticated=allow_unauthenticated,
            config_tokens=config.api_tokens if config is not None else None,
        )
        run_transport = "sse" if normalized == "sse" else "http"
        mcp.run(
            transport=run_transport,
            host=host,
            port=port,
            middleware=api_token_middleware(),
        )
        return
    mcp.run(transport="stdio")


from crossgraph.http_api import register_http_api  # noqa: E402
from crossgraph.ui.views import register_http_ui  # noqa: E402

register_http_api(mcp)
register_http_ui(mcp)
