from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from crossgraph.cli import app
from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.scanner import reindex_workspace
from crossgraph.store import open_store

runner = CliRunner()
FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"


def _copy_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURES, workspace)
    db_path = workspace / ".crossgraph" / "graph.db"
    config_path = workspace / "crossgraph.yaml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace(
            "sqlite:///./.crossgraph/graph.db",
            f"sqlite:///{db_path}",
        ),
        encoding="utf-8",
    )
    return workspace


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _init_git_repos(workspace: Path) -> None:
    for child in workspace.iterdir():
        if not child.is_dir() or child.name.startswith("."):
            continue
        _git(child, "init")
        _git(child, "config", "user.email", "crossgraph@example.com")
        _git(child, "config", "user.name", "CrossGraph Tests")
        _git(child, "add", ".")
        _git(child, "commit", "-m", "initial")


def _scan(workspace: Path, *, full: bool = False, repos: list[str] | None = None):
    config = load_config(config_path=workspace / "crossgraph.yaml")
    db_url = config.resolved_db_url()
    return reindex_workspace(config=config, db_url=db_url, full=full, repos=repos)


def test_second_scan_skips_unchanged_files(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    first = _scan(workspace)
    first.store.close()
    second = _scan(workspace)
    try:
        assert first.stats.files_added > 0
        assert second.stats.incremental is True
        assert second.stats.files_added == 0
        assert second.stats.files_modified == 0
        assert second.stats.files_deleted == 0
        assert second.stats.files_unchanged == first.stats.files_added
        symbols = {(node.repo, node.name) for node in second.store.list_nodes(kind=NodeKind.SYMBOL)}
        assert ("order-service", "OrderController") in symbols
        assert second.store.list_edges(kind=EdgeKind.HTTP_CALLS)
    finally:
        second.store.close()


def test_hash_fallback_detects_modified_file(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    first = _scan(workspace)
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

    second = _scan(workspace)
    try:
        assert second.stats.files_modified >= 1
        assert second.stats.files_unchanged > 0
        endpoints = [
            node
            for node in second.store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)
            if node.repo == "order-service"
        ]
        paths = {node.extra.get("path") for node in endpoints}
        assert "/api/orders-v2" in paths
        assert "/api/orders" not in paths
        http_edges = second.store.list_edges(kind=EdgeKind.HTTP_CALLS)
        stale = [
            edge
            for edge in http_edges
            if edge.extra.get("path") == "/api/orders" and edge.extra.get("server_repo") == "order-service"
        ]
        assert stale == []
    finally:
        second.store.close()


def test_git_diff_detects_committed_modification(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    _init_git_repos(workspace)
    first = _scan(workspace)
    first.store.close()

    source = workspace / "inventory-service" / "app" / "main.py"
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\ndef inventory_health() -> str:\n    return 'ok'\n",
        encoding="utf-8",
    )
    _git(workspace / "inventory-service", "add", "app/main.py")
    _git(workspace / "inventory-service", "commit", "-m", "add health")

    second = _scan(workspace)
    try:
        assert second.stats.files_modified >= 1
        names = {node.name for node in second.store.list_nodes(kind=NodeKind.SYMBOL, repo="inventory-service")}
        assert "inventory_health" in names
        state = second.store.get_repo_scan_state("inventory-service")
        assert state is not None
        assert state["last_commit_sha"]
        hashes = second.store.get_file_hashes("inventory-service")
        assert "app/main.py" in hashes
        assert hashes["app/main.py"]["content_sha256"]
    finally:
        second.store.close()


def test_deleted_file_removes_symbols_and_cross_repo_edges(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    first = _scan(workspace)
    try:
        assert first.store.list_edges(kind=EdgeKind.HTTP_CALLS)
        frontend_calls = [
            node
            for node in first.store.list_nodes(kind=NodeKind.HTTP_CLIENT_CALL)
            if node.repo == "frontend"
        ]
        assert frontend_calls
    finally:
        first.store.close()

    (workspace / "frontend" / "src" / "api" / "orders.ts").unlink()
    second = _scan(workspace)
    try:
        assert second.stats.files_deleted >= 1
        remaining = [
            node
            for node in second.store.list_nodes(kind=NodeKind.HTTP_CLIENT_CALL)
            if node.repo == "frontend" and node.path == "src/api/orders.ts"
        ]
        assert remaining == []
        symbols = [
            node
            for node in second.store.list_nodes(kind=NodeKind.SYMBOL, repo="frontend")
            if node.path == "src/api/orders.ts"
        ]
        assert symbols == []
        http_edges = second.store.list_edges(kind=EdgeKind.HTTP_CALLS)
        frontend_http = [
            edge
            for edge in http_edges
            if edge.extra.get("client_repo") == "frontend"
        ]
        assert frontend_http == []
    finally:
        second.store.close()


def test_full_and_repo_cli_flags(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    db_url = f"sqlite:///{workspace / '.crossgraph' / 'graph.db'}"
    first = runner.invoke(
        app,
        [
            "scan",
            "--config",
            str(workspace / "crossgraph.yaml"),
            "--workspace",
            str(workspace),
            "--db-url",
            db_url,
        ],
    )
    assert first.exit_code == 0, first.output
    first_summary = json.loads(first.output)
    assert first_summary["incremental"] is True
    assert first_summary["files_added"] > 0

    store = open_store(db_url)
    try:
        frontend_files = len(store.list_nodes(kind=NodeKind.FILE, repo="frontend"))
        order_files = len(store.list_nodes(kind=NodeKind.FILE, repo="order-service"))
        assert frontend_files > 0 and order_files > 0
    finally:
        store.close()

    source = workspace / "frontend" / "src" / "api" / "orders.ts"
    source.write_text(
        source.read_text(encoding="utf-8") + "\nexport const scanned = true;\n",
        encoding="utf-8",
    )
    repo_scan = runner.invoke(
        app,
        [
            "scan",
            "--config",
            str(workspace / "crossgraph.yaml"),
            "--workspace",
            str(workspace),
            "--db-url",
            db_url,
            "--repo",
            "frontend",
        ],
    )
    assert repo_scan.exit_code == 0, repo_scan.output
    repo_summary = json.loads(repo_scan.output)
    assert repo_summary["repos"] == ["frontend", "order-service", "inventory-service", "fulfillment"]
    assert repo_summary["scanned_repos"] == ["frontend"]
    assert repo_summary["repos_scanned"] == 1
    assert repo_summary["files_modified"] >= 1

    full_scan = runner.invoke(
        app,
        [
            "scan",
            "--full",
            "--config",
            str(workspace / "crossgraph.yaml"),
            "--workspace",
            str(workspace),
            "--db-url",
            db_url,
        ],
    )
    assert full_scan.exit_code == 0, full_scan.output
    full_summary = json.loads(full_scan.output)
    assert full_summary["incremental"] is False
    assert full_summary["files_added"] > 0
    store = open_store(db_url)
    try:
        names = {node.name for node in store.list_nodes(kind=NodeKind.SYMBOL)}
        assert "OrderController" in names
        assert store.get_file_hashes("frontend")
    finally:
        store.close()


def test_store_deletes_only_target_file(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    outcome = _scan(workspace)
    store = outcome.store
    try:
        before_order = store.list_nodes(kind=NodeKind.SYMBOL, repo="order-service")
        deleted = store.delete_file_owned(
            "order-service",
            "src/main/java/com/example/orders/OrderController.java",
        )
        assert deleted > 0
        remaining_paths = {
            node.path for node in store.list_nodes(kind=NodeKind.SYMBOL, repo="order-service")
        }
        assert "src/main/java/com/example/orders/OrderController.java" not in remaining_paths
        assert any(node.path != "src/main/java/com/example/orders/OrderController.java" for node in before_order)
        frontend = store.list_nodes(kind=NodeKind.SYMBOL, repo="frontend")
        assert frontend
    finally:
        store.close()
