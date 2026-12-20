"""FastMCP server exposing CrossGraph query tools."""

from __future__ import annotations

import os
from typing import Any

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

from crossgraph.query import QueryService
from crossgraph.store import GraphStore, open_store

mcp = FastMCP(
    name="CrossGraph",
    instructions=(
        "CrossGraph is a multi-repo code and system graph. Use list_repos, "
        "search_symbols, get_symbol_context, list_boundaries, trace_cross_repo, "
        "and blast_radius to explore services, HTTP APIs, databases, Kafka, RabbitMQ, "
        "NATS, SQS, SNS, gRPC, GraphQL, OpenAPI, schema migrations, Kubernetes / Helm / Compose wiring, "
        "and BPMN / DMN workflows."
    ),
)

_STORE: GraphStore | None = None
_QUERIES: QueryService | None = None


def configure_store(db_url: str, *, readonly: bool = False) -> GraphStore:
    global _STORE, _QUERIES
    if _STORE is not None:
        _STORE.close()
    _STORE = open_store(db_url, readonly=readonly)
    _QUERIES = QueryService(_STORE)
    return _STORE


def get_queries() -> QueryService:
    if _QUERIES is None:
        db_url = os.environ.get("CROSSGRAPH_DB_URL", "sqlite:///./.crossgraph/graph.db")
        readonly = os.environ.get("CROSSGRAPH_READONLY", "").lower() in {"1", "true", "yes"}
        configure_store(db_url, readonly=readonly)
    assert _QUERIES is not None
    return _QUERIES


@mcp.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


@mcp.custom_route("/ready", methods=["GET"])
async def ready(_request: Request) -> JSONResponse:
    try:
        repos = get_queries().list_repos()
        return JSONResponse({"status": "ready", "repos": len(repos)})
    except Exception as exc:  # pragma: no cover - defensive health path
        return JSONResponse({"status": "error", "detail": str(exc)}, status_code=503)


@mcp.tool
def list_repos() -> list[dict[str, Any]]:
    """List indexed repositories with file and symbol counts."""
    return get_queries().list_repos()


@mcp.tool
def search_symbols(
    query: str,
    kind: str | None = None,
    repo: str | None = None,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Search symbols and related graph nodes by name, path, or identifier."""
    return get_queries().search_symbols(query, kind=kind, repo=repo, limit=limit)


@mcp.tool
def get_symbol_context(name_or_id: str) -> dict[str, Any]:
    """Return a symbol or node with its file, neighbors, and incident edges."""
    return get_queries().get_symbol_context(name_or_id)


@mcp.tool
def list_boundaries(kind: str | None = None) -> list[dict[str, Any]]:
    """List HTTP, OpenAPI, SQL, Kafka, RabbitMQ, NATS, SQS, SNS, gRPC, GraphQL, Kubernetes, infra, BPMN, and DMN boundary nodes and their edges."""
    return get_queries().list_boundaries(kind=kind)


@mcp.tool
def trace_cross_repo(name_or_id: str, depth: int = 6) -> dict[str, Any]:
    """Trace deterministic cross-repo hops from a symbol, endpoint, table, topic, subject, queue, gRPC method, GraphQL operation, BPMN process, DMN decision, or infra service."""
    return get_queries().trace_cross_repo(name_or_id, depth=depth)


@mcp.tool
def blast_radius(name_or_id: str, depth: int = 5) -> dict[str, Any]:
    """Compute the cross-repo blast radius of a symbol, endpoint, table, topic, subject, queue, gRPC method, GraphQL operation, BPMN process, DMN decision, or infra service."""
    return get_queries().blast_radius(name_or_id, depth=depth)


def run_server(
    *,
    db_url: str,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
    readonly: bool = False,
) -> None:
    configure_store(db_url, readonly=readonly)
    normalized = transport.lower()
    if normalized in {"http", "streamable-http", "streamable_http"}:
        mcp.run(transport="http", host=host, port=port)
        return
    if normalized == "sse":
        mcp.run(transport="sse", host=host, port=port)
        return
    mcp.run(transport="stdio")
