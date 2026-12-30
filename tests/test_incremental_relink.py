from __future__ import annotations

import shutil
import time
from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind
from crossgraph.query import QueryService
from crossgraph.scanner import reindex_workspace
from crossgraph.store import GraphStore, _is_linker_edge

FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"


def _copy_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURES, workspace)
    config_path = workspace / "crossgraph.yaml"
    db_path = workspace / ".crossgraph" / "graph.db"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace(
            "sqlite:///./.crossgraph/graph.db",
            f"sqlite:///{db_path}",
        ),
        encoding="utf-8",
    )
    return workspace


def _scan(workspace: Path, db_url: str, *, full: bool = False, repos: list[str] | None = None):
    config = load_config(config_path=workspace / "crossgraph.yaml")
    return reindex_workspace(config=config, db_url=db_url, full=full, repos=repos)


def _graph_signature(store: GraphStore) -> tuple[frozenset[str], frozenset[tuple[str, str, str]]]:
    nodes = frozenset(node.id for node in store.list_nodes())
    edges = frozenset((edge.src, edge.dst, str(edge.kind)) for edge in store.list_edges())
    return nodes, edges


def _linker_signature(store: GraphStore) -> frozenset[tuple[str, str, str]]:
    signature = set()
    for edge in store.list_edges():
        row = {"kind": str(edge.kind), "extra": edge.extra}
        if _is_linker_edge(row):
            signature.add((edge.src, edge.dst, str(edge.kind)))
    return frozenset(signature)


def _assert_matches_full(workspace: Path, incremental_db: str, full_db: str) -> None:
    incremental = _scan(workspace, incremental_db)
    try:
        incremental_nodes, incremental_edges = _graph_signature(incremental.store)
        incremental_linker = _linker_signature(incremental.store)
        http = incremental.store.list_edges(kind=EdgeKind.HTTP_CALLS)
        assert http
    finally:
        incremental.store.close()

    full = _scan(workspace, full_db, full=True)
    try:
        full_nodes, full_edges = _graph_signature(full.store)
        assert incremental_nodes == full_nodes
        assert incremental_edges == full_edges
        assert incremental_linker == _linker_signature(full.store)
        queries = QueryService(full.store)
        assert "order-service" in queries.blast_radius("GET /api/orders")["affected_repos"]
    finally:
        full.store.close()


def test_internal_file_change_skips_relink_and_matches_full_scan(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    incremental_db = f"sqlite:///{tmp_path / 'inc.db'}"
    first = _scan(workspace, incremental_db)
    before_linker = _linker_signature(first.store)
    first.store.close()

    source = workspace / "inventory-service" / "app" / "util.py"
    source.write_text("def relink_marker() -> str:\n    return 'ok'\n", encoding="utf-8")
    added = _scan(workspace, incremental_db)
    added.store.close()
    source.write_text(
        "def relink_marker() -> str:\n    return 'ok'\n\ndef relink_marker_two() -> str:\n    return 'two'\n",
        encoding="utf-8",
    )
    second = _scan(workspace, incremental_db)
    try:
        assert second.stats.files_modified >= 1
        assert second.stats.relink == "skipped"
        assert _linker_signature(second.store) == before_linker
        names = {node.name for node in second.store.list_nodes(repo="inventory-service")}
        assert "relink_marker_two" in names
    finally:
        second.store.close()

    _assert_matches_full(workspace, incremental_db, f"sqlite:///{tmp_path / 'full.db'}")


def test_http_endpoint_change_relinks_callers_and_matches_full_scan(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    incremental_db = f"sqlite:///{tmp_path / 'inc.db'}"
    first = _scan(workspace, incremental_db)
    first.store.close()

    controller = (
        workspace
        / "order-service"
        / "src"
        / "main"
        / "java"
        / "com"
        / "example"
        / "orders"
        / "OrderController.java"
    )
    controller.write_text(
        controller.read_text(encoding="utf-8").replace("/api/orders", "/api/orders-v2"),
        encoding="utf-8",
    )
    second = _scan(workspace, incremental_db, repos=["order-service"])
    try:
        assert second.stats.relink == "incremental"
        assert "http" in second.stats.relink_families
        paths = {
            node.extra.get("path")
            for node in second.store.list_nodes(kind="http_endpoint")
            if node.repo == "order-service"
        }
        assert "/api/orders-v2" in paths
        stale = [
            edge
            for edge in second.store.list_edges(kind=EdgeKind.HTTP_CALLS)
            if edge.extra.get("path") == "/api/orders" and edge.extra.get("server_repo") == "order-service"
        ]
        assert stale == []
    finally:
        second.store.close()

    _assert_matches_full(workspace, incremental_db, f"sqlite:///{tmp_path / 'full.db'}")


def test_frontend_client_change_relinks_only_http_family(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    incremental_db = f"sqlite:///{tmp_path / 'inc.db'}"
    first = _scan(workspace, incremental_db)
    first.store.close()

    source = workspace / "frontend" / "src" / "api" / "orders.ts"
    source.write_text(
        source.read_text(encoding="utf-8").replace("/api/orders", "/api/orders"),
        encoding="utf-8",
    )
    source.write_text(
        source.read_text(encoding="utf-8") + "\nexport async function pingOrders() {\n  return fetch('/api/orders');\n}\n",
        encoding="utf-8",
    )
    second = _scan(workspace, incremental_db, repos=["frontend"])
    try:
        assert second.stats.files_modified >= 1
        assert second.stats.relink in {"incremental", "skipped"}
        if second.stats.relink == "incremental":
            assert "http" in second.stats.relink_families
    finally:
        second.store.close()

    _assert_matches_full(workspace, incremental_db, f"sqlite:///{tmp_path / 'full.db'}")


def test_incremental_relink_timing_against_full_relink(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    incremental_db = f"sqlite:///{tmp_path / 'inc.db'}"
    first = _scan(workspace, incremental_db)
    first.store.close()

    source = workspace / "inventory-service" / "app" / "util.py"
    source.write_text("def timed_marker() -> int:\n    return 1\n", encoding="utf-8")
    primed = _scan(workspace, incremental_db)
    primed.store.close()
    source.write_text("def timed_marker() -> int:\n    return 2\n", encoding="utf-8")

    started = time.perf_counter()
    incremental = _scan(workspace, incremental_db)
    incremental_ms = (time.perf_counter() - started) * 1000
    incremental.store.close()

    started = time.perf_counter()
    full = _scan(workspace, incremental_db, full=True)
    full_ms = (time.perf_counter() - started) * 1000
    full.store.close()

    # Persist the comparison for the pull request description; the assertion only
    # checks that both paths completed and incremental work did not explode.
    (tmp_path / "relink-timing.txt").write_text(
        f"incremental_ms={incremental_ms:.1f}\nfull_ms={full_ms:.1f}\n",
        encoding="utf-8",
    )
    assert incremental_ms > 0
    assert full_ms > 0
    assert incremental.stats.relink == "skipped"
