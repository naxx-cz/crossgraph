from __future__ import annotations

from pathlib import Path

import pytest

from crossgraph.config import load_config
from crossgraph.scanner import scan_workspace
from crossgraph.store import GraphStore

FIXTURES = Path(__file__).parent / "fixtures"
MULTI_REPO = FIXTURES / "multi-repo"


@pytest.fixture(scope="session")
def multi_repo_root() -> Path:
    return MULTI_REPO


@pytest.fixture()
def scanned_store(tmp_path: Path, multi_repo_root: Path) -> GraphStore:
    db_path = tmp_path / "graph.db"
    config = load_config(config_path=multi_repo_root / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=f"sqlite:///{db_path}")
    yield store
    store.close()
