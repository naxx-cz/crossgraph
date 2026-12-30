from __future__ import annotations

import hashlib
import hmac
import json
import shutil
from pathlib import Path

from starlette.testclient import TestClient

from crossgraph.config import load_config
from crossgraph.mcp_server import configure_runtime, create_http_app
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"


def _prepare(tmp_path: Path) -> tuple[Path, str]:
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURES, workspace)
    db_path = tmp_path / "graph.db"
    db_url = f"sqlite:///{db_path}"
    config = load_config(config_path=workspace / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_runtime(
        db_url=db_url,
        readonly=False,
        config=config,
        config_path=workspace / "crossgraph.yaml",
        workspace=workspace,
    )
    return workspace, db_url


def test_reindex_endpoint_runs_incremental_scan(tmp_path: Path) -> None:
    workspace, _db_url = _prepare(tmp_path)
    source = workspace / "inventory-service" / "app" / "main.py"
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\ndef webhook_health() -> str:\n    return 'ok'\n",
        encoding="utf-8",
    )
    with TestClient(create_http_app()) as client:
        response = client.post("/reindex", json={"repos": ["inventory-service"], "full": False})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["incremental"] is True
    assert payload["files_modified"] >= 1
    assert payload["repos_scanned"] == 1


def test_reindex_requires_secret_when_configured(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path)
    monkeypatch.setenv("CROSSGRAPH_WEBHOOK_SECRET", "s3cret")
    with TestClient(create_http_app()) as client:
        denied = client.post("/reindex", json={})
        allowed = client.post(
            "/reindex",
            json={},
            headers={"Authorization": "Bearer s3cret"},
        )
    assert denied.status_code == 401
    assert allowed.status_code == 200
    assert allowed.json()["files_unchanged"] >= 0


def test_github_webhook_hmac_and_repo_match(tmp_path: Path, monkeypatch) -> None:
    workspace, db_url = _prepare(tmp_path)
    monkeypatch.setenv("CROSSGRAPH_WEBHOOK_SECRET", "gh-secret")
    source = workspace / "frontend" / "src" / "api" / "orders.ts"
    source.write_text(
        source.read_text(encoding="utf-8") + "\nexport const hooked = true;\n",
        encoding="utf-8",
    )
    body = json.dumps({"repository": {"name": "frontend", "full_name": "acme/frontend"}}).encode()
    signature = hmac.new(b"gh-secret", body, hashlib.sha256).hexdigest()
    with TestClient(create_http_app()) as client:
        bad = client.post(
            "/webhooks/git",
            content=body,
            headers={
                "X-GitHub-Event": "push",
                "X-Hub-Signature-256": "sha256=deadbeef",
                "Content-Type": "application/json",
            },
        )
        good = client.post(
            "/webhooks/git",
            content=body,
            headers={
                "X-GitHub-Event": "push",
                "X-Hub-Signature-256": f"sha256={signature}",
                "Content-Type": "application/json",
            },
        )
    assert bad.status_code == 401
    assert good.status_code == 200, good.text
    payload = good.json()
    assert payload["repo"] == "frontend"
    assert payload["files_modified"] >= 1

    from crossgraph.store import open_store

    store = open_store(db_url)
    try:
        extras = [
            node
            for node in store.list_nodes(repo="frontend")
            if node.path == "src/api/orders.ts"
        ]
        assert extras
    finally:
        store.close()


def test_gitlab_webhook_token(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path)
    monkeypatch.setenv("CROSSGRAPH_WEBHOOK_SECRET", "gl-secret")
    body = json.dumps({"project": {"name": "order-service", "path_with_namespace": "acme/order-service"}})
    with TestClient(create_http_app()) as client:
        denied = client.post(
            "/webhooks/git",
            content=body,
            headers={"X-Gitlab-Event": "Push Hook", "X-Gitlab-Token": "wrong"},
        )
        allowed = client.post(
            "/webhooks/git",
            content=body,
            headers={"X-Gitlab-Event": "Push Hook", "X-Gitlab-Token": "gl-secret"},
        )
    assert denied.status_code == 401
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["repo"] == "order-service"


def test_readonly_rejects_reindex_and_webhook(tmp_path: Path) -> None:
    workspace, db_url = _prepare(tmp_path)
    config = load_config(config_path=workspace / "crossgraph.yaml")
    configure_runtime(
        db_url=config.resolved_db_url(db_url, readonly=True),
        readonly=True,
        config=config,
        config_path=workspace / "crossgraph.yaml",
        workspace=workspace,
    )
    with TestClient(create_http_app()) as client:
        reindex = client.post("/reindex", json={})
        webhook = client.post(
            "/webhooks/git",
            json={"repository": {"name": "frontend"}},
            headers={"X-GitHub-Event": "push"},
        )
    assert reindex.status_code in {403, 405}
    assert webhook.status_code in {403, 405}
    assert "read-only" in reindex.json()["detail"]
    assert "read-only" in webhook.json()["detail"]
