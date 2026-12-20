from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from sqlalchemy import text

from crossgraph.config import load_config
from crossgraph.models import NodeKind
from crossgraph.scanner import reindex_workspace
from crossgraph.store import open_store

FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"
PG_URL = os.environ.get("CROSSGRAPH_TEST_DATABASE_URL")


def _reset_postgres(db_url: str) -> None:
    store = open_store(db_url)
    try:
        with store.engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS edges, nodes, graph_meta, scan_repos, file_hashes CASCADE"))
    finally:
        store.close()


@pytest.mark.skipif(not PG_URL, reason="PostgreSQL URL not configured")
def test_postgres_incremental_scan(tmp_path: Path) -> None:
    assert PG_URL is not None
    _reset_postgres(PG_URL)
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURES, workspace)
    config = load_config(config_path=workspace / "crossgraph.yaml")
    first = reindex_workspace(config=config, db_url=PG_URL)
    added = first.stats.files_added
    first.store.close()
    second = reindex_workspace(config=config, db_url=PG_URL)
    try:
        assert added > 0
        assert second.stats.files_modified == 0
        assert second.stats.files_unchanged == added
        source = workspace / "inventory-service" / "app" / "models.py"
        source.write_text(
            source.read_text(encoding="utf-8") + "\n\ndef pg_marker() -> str:\n    return 'ok'\n",
            encoding="utf-8",
        )
    finally:
        second.store.close()

    third = reindex_workspace(config=config, db_url=PG_URL)
    try:
        assert third.stats.files_modified >= 1
        names = {node.name for node in third.store.list_nodes(kind=NodeKind.SYMBOL)}
        assert "pg_marker" in names
        assert third.store.get_file_hashes("inventory-service")
    finally:
        third.store.close()
