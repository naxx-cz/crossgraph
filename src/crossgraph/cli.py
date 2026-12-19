"""CrossGraph command-line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer

from crossgraph.config import default_config_yaml, load_config
from crossgraph.extract.treesitter import grammar_status
from crossgraph.mcp_server import run_server
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace
from crossgraph.store import open_store

app = typer.Typer(
    name="crossgraph",
    help="Multi-repo code and system graph engine for AI coding agents.",
    no_args_is_help=True,
)


def _print(data: Any, *, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(data, indent=2, default=str))
        return
    typer.echo(json.dumps(data, indent=2, default=str))


def _load_queries(
    db_url: str | None,
    config_path: Path | None,
    workspace: Path | None,
    *,
    readonly: bool = False,
) -> QueryService:
    config = load_config(config_path=config_path, workspace=workspace)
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
) -> None:
    """Scan repositories and persist the unified graph."""
    loaded = load_config(config_path=config, workspace=workspace.resolve())
    graph, store = scan_workspace(config=loaded, db_url=db_url)
    summary = {
        "workspace": str(loaded.workspace),
        "repos": [repo.name for repo in loaded.repos],
        "nodes": len(graph.nodes),
        "edges": len(graph.edges),
        "db_url": store.db_url,
        "grammars": grammar_status(),
    }
    store.close()
    _print(summary, as_json=as_json)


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
    db_url: str | None = typer.Option(None, "--db-url"),
    config: Path | None = typer.Option(None, "--config", "-c"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w"),
    readonly: bool = typer.Option(False, "--readonly"),
) -> None:
    """Compute cross-repo blast radius for a graph node."""
    service = _load_queries(db_url, config, workspace.resolve(), readonly=readonly)
    _print(service.blast_radius(target, depth=depth), as_json=True)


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
) -> None:
    """Start the CrossGraph MCP server."""
    loaded = load_config(config_path=config, workspace=workspace.resolve())
    run_server(
        db_url=loaded.resolved_db_url(db_url, readonly=readonly),
        transport=transport,
        host=host,
        port=port,
        readonly=readonly,
    )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
