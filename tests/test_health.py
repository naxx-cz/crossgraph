from __future__ import annotations

from pathlib import Path

from starlette.testclient import TestClient

from crossgraph.config import env_database_url, load_config
from crossgraph.mcp_server import configure_runtime, create_http_app
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"


def test_health_returns_ok_json(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURES / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_runtime(
        db_url=db_url,
        readonly=True,
        config=config,
        config_path=FIXTURES / "crossgraph.yaml",
        workspace=FIXTURES,
    )
    with TestClient(create_http_app()) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_reports_indexed_repos(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURES / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_runtime(
        db_url=db_url,
        readonly=True,
        config=config,
        config_path=FIXTURES / "crossgraph.yaml",
        workspace=FIXTURES,
    )
    with TestClient(create_http_app()) as client:
        response = client.get("/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["repos"] == 4


def test_database_url_env_alias(monkeypatch) -> None:
    monkeypatch.delenv("CROSSGRAPH_DB_URL", raising=False)
    monkeypatch.setenv("CROSSGRAPH_DATABASE_URL", "postgresql+psycopg://crossgraph:crossgraph@postgres:5432/crossgraph")
    assert env_database_url() == "postgresql+psycopg://crossgraph:crossgraph@postgres:5432/crossgraph"

    monkeypatch.setenv("CROSSGRAPH_DB_URL", "sqlite:///./.crossgraph/graph.db")
    assert env_database_url() == "sqlite:///./.crossgraph/graph.db"
