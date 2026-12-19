"""Workspace scan orchestration."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from crossgraph.config import CrossGraphConfig, load_config
from crossgraph.extract.pipeline import extract_repository
from crossgraph.linker import link_graph
from crossgraph.models import Graph
from crossgraph.store import GraphStore, open_store


def scan_workspace(
    config: CrossGraphConfig | None = None,
    *,
    config_path: Path | None = None,
    workspace: Path | None = None,
    db_url: str | None = None,
) -> tuple[Graph, GraphStore]:
    config = config or load_config(config_path=config_path, workspace=workspace)
    graph = Graph()
    for repo in config.repos:
        extract_repository(repo, graph, ignore=config.ignore)
    link_graph(graph)
    store = open_store(config.resolved_db_url(db_url), readonly=False)
    store.replace_graph(
        graph,
        meta={
            "workspace": str(config.workspace),
            "name": config.name,
            "repos": [repo.name for repo in config.repos],
            "scanned_at": datetime.now(UTC).isoformat(),
        },
    )
    return graph, store
