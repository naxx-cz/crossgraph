"""CrossGraph command-line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer

from crossgraph import package_version
from crossgraph.config import (
    ConfigError,
    CrossGraphConfig,
    default_config_yaml,
    load_config,
)
from crossgraph.diagram import (
    export_blast,
    export_impact,
    normalize_export_format,
    render_export_text,
)
from crossgraph.extract.treesitter import grammar_status
from crossgraph.http_auth import HttpAuthError
from crossgraph.mcp_server import run_server
from crossgraph.query import QueryService
from crossgraph.store import open_store

app = typer.Typer(
    name="crossgraph",
    help="Multi-repo code and system graph engine for AI coding agents.",
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"crossgraph {package_version()}")
        raise typer.Exit()


@app.callback()
def _root(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show the installed CrossGraph version and exit.",
    ),
) -> None:
    """Multi-repo code and system graph engine for AI coding agents."""
    del version


def _load_config(config_path: Path | None, workspace: Path | None) -> CrossGraphConfig:
    try:
        return load_config(config_path=config_path, workspace=workspace)
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None


def _print(data: Any, *, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(data, indent=2, default=str))
        return
    typer.echo(json.dumps(data, indent=2, default=str))


def _emit_text(text: str, output: Path | None) -> None:
    if output is not None:
        output.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        typer.echo(f"Wrote {output}")
        return
    typer.echo(text, nl=not text.endswith("\n"))


def _export_format(value: str) -> str:
    try:
        return normalize_export_format(value)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _load_queries(
    db_url: str | None,
    config_path: Path | None,
    workspace: Path | None,
    *,
    readonly: bool = False,
) -> QueryService:
    config = _load_config(config_path, workspace)
    store = open_store(config.resolved_db_url(db_url, readonly=readonly), readonly=readonly)
    return QueryService(store)


@app.command()
def init(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Workspace directory."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing crossgraph.yaml."),
) -> None:
    """Create crossgraph.yaml and the local .crossgraph directory."""
    workspace = workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    config_path = workspace / "crossgraph.yaml"
    if config_path.exists() and not force:
        raise typer.BadParameter(f"{config_path} already exists; pass --force to overwrite")
    config_path.write_text(default_config_yaml(workspace.name), encoding="utf-8")
    (workspace / ".crossgraph").mkdir(exist_ok=True)
    typer.echo(f"Initialized CrossGraph workspace at {workspace}")


@app.command()
def scan(
    config: Path | None = typer.Option(None, "--config", "-c", help="Path to crossgraph.yaml."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Workspace directory."),
    db_url: str | None = typer.Option(None, "--db-url", help="SQLAlchemy database URL."),
    as_json: bool = typer.Option(True, "--json/--text", help="Print a JSON summary."),
    full: bool = typer.Option(False, "--full", help="Force a full rebuild instead of an incremental scan."),
    repo: list[str] | None = typer.Option(
        None,
        "--repo",
        help="Scan only the named repository. Repeat to select multiple repositories.",
    ),
) -> None:
    """Scan repositories and persist the unified graph."""
    from crossgraph.scanner import reindex_workspace

    loaded = _load_config(config, workspace.resolve())
    try:
        outcome = reindex_workspace(
            config=loaded,
            db_url=db_url,
            full=full,
            repos=repo or None,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    graph, store, stats = outcome.graph, outcome.store, outcome.stats
    summary = {
        "workspace": str(loaded.workspace),
        "repos": [item.name for item in loaded.repos],
        "nodes": len(graph.nodes),
        "edges": len(graph.edges),
        "db_url": store.db_url,
        "grammars": grammar_status(),
        **stats.to_dict(),
    }
    store.close()
    if as_json:
        _print(summary, as_json=True)
        return
    typer.echo(
        "Scan complete: "
        f"repos_scanned={stats.repos_scanned} "
        f"files_added={stats.files_added} "
        f"files_modified={stats.files_modified} "
        f"files_deleted={stats.files_deleted} "
        f"files_unchanged={stats.files_unchanged} "
        f"duration_ms={stats.duration_ms} "
        f"incremental={str(stats.incremental).lower()}"
    )


@app.command("import-scip")
def import_scip(
    path: Path = typer.Argument(..., help="Path to a .scip file or a directory of <repo>.scip indexes."),
    repo: str | None = typer.Option(None, "--repo", help="Repository name that owns this SCIP index."),
    config: Path | None = typer.Option(None, "--config", "-c", help="Path to crossgraph.yaml."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Workspace directory."),
    db_url: str | None = typer.Option(None, "--db-url", help="SQLAlchemy database URL."),
) -> None:
    """Import a SCIP index and persist compiler-grade symbol edges."""
    from crossgraph.scip.importer import import_scip_path

    loaded = _load_config(config, workspace.resolve())
    store = open_store(loaded.resolved_db_url(db_url), readonly=False)
    try:
        results = import_scip_path(store, path, repo_name=repo, config=loaded)
    except (FileNotFoundError, ValueError) as exc:
        store.close()
        raise typer.BadParameter(str(exc)) from exc
    payload = {
        "imported": [item.to_dict() for item in results],
        "db_url": store.db_url,
        "nodes": len(store.list_nodes()),
        "edges": len(store.list_edges()),
    }
    store.close()
    _print(payload, as_json=True)


@app.command()
def search(
    query: str = typer.Argument(..., help="Search query."),
    kind: str | None = typer.Option(None, "--kind", help="Optional node kind filter."),
    repo: str | None = typer.Option(None, "--repo", help="Optional repository filter."),
    limit: int = typer.Option(25, "--limit", help="Maximum results."),
    db_url: str | None = typer.Option(None, "--db-url"),
    config: Path | None = typer.Option(None, "--config", "-c"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w"),
    readonly: bool = typer.Option(False, "--readonly", help="Open SQLite in immutable read-only mode."),
) -> None:
    """Search the persisted graph."""
    service = _load_queries(db_url, config, workspace.resolve(), readonly=readonly)
    _print(service.search_symbols(query, kind=kind, repo=repo, limit=limit), as_json=True)


@app.command()
def impact(
    target: str = typer.Argument(..., help="Symbol, endpoint, table, topic, or queue."),
    depth: int = typer.Option(5, "--depth", help="Traversal depth."),
    fmt: str = typer.Option("json", "--format", help="Output format: json, mermaid, or html."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write the result to this file."),
    max_items: int = typer.Option(25, "--max-items", help="Maximum diagram nodes before truncation."),
    token_budget: int | None = typer.Option(
        None,
        "--token-budget",
        help="Approximate token budget for mermaid/html diagrams.",
    ),
    db_url: str | None = typer.Option(None, "--db-url"),
    config: Path | None = typer.Option(None, "--config", "-c"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w"),
    readonly: bool = typer.Option(False, "--readonly"),
) -> None:
    """Compute cross-repo blast radius for a graph node."""
    service = _load_queries(db_url, config, workspace.resolve(), readonly=readonly)
    payload = service.blast_radius(target, depth=depth)
    export_fmt = _export_format(fmt)
    if export_fmt == "json":
        if output is not None:
            _emit_text(json.dumps(payload, indent=2, default=str), output)
            return
        _print(payload, as_json=True)
        return
    exported = export_blast(
        payload,
        fmt=export_fmt,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=True,
    )
    _emit_text(render_export_text(exported, export_fmt), output)


@app.command("impact-diff")
def impact_diff(
    repo: str = typer.Option(..., "--repo", help="Repository name that owns the change."),
    diff: str | None = typer.Option(None, "--diff", help="Unified git diff string, or a path to a diff file."),
    changed_file: list[str] | None = typer.Option(
        None,
        "--changed-file",
        help="Changed file path. Repeat to pass multiple files.",
    ),
    git_ref: str | None = typer.Option(None, "--git-ref", help="Git range such as HEAD~1..HEAD or main..HEAD."),
    max_depth: int = typer.Option(3, "--max-depth", help="Transitive blast-radius depth."),
    fmt: str = typer.Option("json", "--format", help="Output format: json, mermaid, or html."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write the result to this file."),
    max_items: int = typer.Option(25, "--max-items", help="Maximum diagram nodes before truncation."),
    token_budget: int | None = typer.Option(
        None,
        "--token-budget",
        help="Approximate token budget for mermaid/html diagrams.",
    ),
    db_url: str | None = typer.Option(None, "--db-url"),
    config: Path | None = typer.Option(None, "--config", "-c"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w"),
    readonly: bool = typer.Option(False, "--readonly"),
) -> None:
    """Compute cross-repo impact for a diff, changed files, or git ref."""
    service = _load_queries(db_url, config, workspace.resolve(), readonly=readonly)
    diff_text = diff
    if diff:
        candidate = Path(diff)
        if candidate.exists() and candidate.is_file():
            diff_text = candidate.read_text(encoding="utf-8")
    payload = service.impact_of_diff(
        repo,
        diff=diff_text,
        changed_files=changed_file,
        git_ref=git_ref,
        max_depth=max_depth,
    )
    export_fmt = _export_format(fmt)
    if export_fmt == "json":
        if output is not None:
            _emit_text(json.dumps(payload, indent=2, default=str), output)
            return
        _print(payload, as_json=True)
        return
    exported = export_impact(
        service.store,
        payload,
        fmt=export_fmt,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=True,
    )
    _emit_text(render_export_text(exported, export_fmt), output)


@app.command()
def orphans(
    repo: str | None = typer.Option(None, "--repo", help="Optional repository filter."),
    kind: list[str] | None = typer.Option(
        None,
        "--kind",
        help="Optional boundary kind filter. Repeat for multiple kinds.",
    ),
    db_url: str | None = typer.Option(None, "--db-url"),
    config: Path | None = typer.Option(None, "--config", "-c"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w"),
    readonly: bool = typer.Option(False, "--readonly"),
) -> None:
    """Find dangling or asymmetric cross-repo boundaries."""
    service = _load_queries(db_url, config, workspace.resolve(), readonly=readonly)
    _print(service.find_orphan_boundaries(repo=repo, kinds=kind), as_json=True)


@app.command("explain-flow")
def explain_flow_cmd(
    start: str = typer.Argument(..., help="Boundary name, symbol, endpoint, topic, process key, or node ID."),
    target: str | None = typer.Option(None, "--target", help="Optional destination boundary or repo node."),
    direction: str = typer.Option("downstream", "--direction", help="downstream, upstream, or both."),
    max_depth: int = typer.Option(5, "--max-depth", help="Traversal depth."),
    db_url: str | None = typer.Option(None, "--db-url"),
    config: Path | None = typer.Option(None, "--config", "-c"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w"),
    readonly: bool = typer.Option(False, "--readonly"),
) -> None:
    """Explain an end-to-end cross-repo execution flow."""
    service = _load_queries(db_url, config, workspace.resolve(), readonly=readonly)
    _print(
        service.explain_flow(start, target=target, direction=direction, max_depth=max_depth),
        as_json=True,
    )


@app.command()
def serve(
    db_url: str | None = typer.Option(None, "--db-url", help="SQLAlchemy database URL."),
    config: Path | None = typer.Option(None, "--config", "-c"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w"),
    transport: str = typer.Option(
        "stdio",
        "--transport",
        help="MCP transport: stdio, http, or streamable-http.",
    ),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
    readonly: bool = typer.Option(
        False,
        "--readonly",
        help="Open SQLite with immutable=1 for snapshot distribution.",
    ),
    allow_unauthenticated: bool = typer.Option(
        False,
        "--allow-unauthenticated",
        help=(
            "Allow HTTP transports to bind a non-loopback host without CROSSGRAPH_API_TOKEN. "
            "Ignored for stdio."
        ),
    ),
    no_ui: bool = typer.Option(
        False,
        "--no-ui",
        help="Disable the read-only web UI at /ui. JSON API routes stay available.",
    ),
) -> None:
    """Start the CrossGraph MCP server."""
    loaded = _load_config(config, workspace.resolve())
    try:
        run_server(
            db_url=loaded.resolved_db_url(db_url, readonly=readonly),
            transport=transport,
            host=host,
            port=port,
            readonly=readonly,
            config=loaded,
            config_path=config,
            workspace=workspace.resolve(),
            allow_unauthenticated=allow_unauthenticated,
            ui_enabled=not no_ui,
        )
    except HttpAuthError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None


def main() -> None:
    app()


if __name__ == "__main__":
    main()
