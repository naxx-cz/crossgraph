from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient
from typer.testing import CliRunner

from crossgraph.cli import app
from crossgraph.config import load_config, parse_config
from crossgraph.http_auth import (
    HttpAuthError,
    configure_config_tokens,
    configured_api_tokens,
    is_loopback_host,
    prepare_http_auth,
)
from crossgraph.mcp_server import configure_runtime, create_http_app
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"
runner = CliRunner()


def _prepare(tmp_path: Path) -> None:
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
    configure_config_tokens(config.api_tokens)


def test_env_tokens_support_rotation(monkeypatch) -> None:
    configure_config_tokens([])
    monkeypatch.setenv("CROSSGRAPH_API_TOKEN", "new-token,old-token")
    monkeypatch.delenv("CROSSGRAPH_API_TOKENS", raising=False)
    assert configured_api_tokens() == ["new-token", "old-token"]

    monkeypatch.setenv("CROSSGRAPH_API_TOKENS", "third-token")
    assert configured_api_tokens() == ["new-token", "old-token", "third-token"]


def test_config_tokens_merge_with_env(monkeypatch) -> None:
    monkeypatch.setenv("CROSSGRAPH_API_TOKEN", "env-token")
    configure_config_tokens(["yaml-token"])
    assert configured_api_tokens() == ["env-token", "yaml-token"]
    configure_config_tokens([])


def test_parse_auth_tokens_from_yaml(tmp_path: Path) -> None:
    config = parse_config(
        {"auth": {"api_token": "one", "api_tokens": ["two", "one"]}},
        workspace=tmp_path,
    )
    assert config.api_tokens == ["one", "two", "one"]


def test_loopback_hosts() -> None:
    assert is_loopback_host("127.0.0.1")
    assert is_loopback_host("localhost")
    assert is_loopback_host("::1")
    assert not is_loopback_host("0.0.0.0")
    assert not is_loopback_host("10.0.0.8")


def test_non_loopback_without_token_refuses_unless_allowed(monkeypatch) -> None:
    monkeypatch.delenv("CROSSGRAPH_API_TOKEN", raising=False)
    monkeypatch.delenv("CROSSGRAPH_API_TOKENS", raising=False)
    configure_config_tokens([])
    with pytest.raises(HttpAuthError, match="Refusing to start"):
        prepare_http_auth(host="0.0.0.0", allow_unauthenticated=False)
    tokens = prepare_http_auth(host="0.0.0.0", allow_unauthenticated=True)
    assert tokens == []


def test_loopback_without_token_warns_and_starts(monkeypatch, capsys) -> None:
    monkeypatch.delenv("CROSSGRAPH_API_TOKEN", raising=False)
    monkeypatch.delenv("CROSSGRAPH_API_TOKENS", raising=False)
    monkeypatch.delenv("CROSSGRAPH_WEBHOOK_SECRET", raising=False)
    configure_config_tokens([])
    assert prepare_http_auth(host="127.0.0.1") == []
    err = capsys.readouterr().err
    assert "CROSSGRAPH_WEBHOOK_SECRET is not set" in err
    assert "loopback" in err


def test_mcp_requires_bearer_when_token_configured(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path)
    monkeypatch.setenv("CROSSGRAPH_API_TOKEN", "mcp-secret")
    with TestClient(create_http_app()) as client:
        denied = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
        health = client.get("/health")
        allowed = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={
                "Authorization": "Bearer mcp-secret",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
        )
        rotated = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={
                "Authorization": "Bearer previous-secret",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
        )
    assert denied.status_code == 401
    assert denied.headers["www-authenticate"] == "Bearer"
    assert health.status_code == 200
    assert allowed.status_code != 401
    assert rotated.status_code == 401


def test_rotated_token_is_accepted(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path)
    monkeypatch.setenv("CROSSGRAPH_API_TOKEN", "current,previous")
    with TestClient(create_http_app()) as client:
        current = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={
                "Authorization": "Bearer current",
                "Accept": "application/json, text/event-stream",
            },
        )
        previous = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={
                "Authorization": "Bearer previous",
                "Accept": "application/json, text/event-stream",
            },
        )
    assert current.status_code != 401
    assert previous.status_code != 401


def test_reindex_accepts_api_token_or_webhook_secret(tmp_path: Path, monkeypatch) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURES / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_runtime(
        db_url=db_url,
        readonly=False,
        config=config,
        config_path=FIXTURES / "crossgraph.yaml",
        workspace=FIXTURES,
    )
    configure_config_tokens([])
    monkeypatch.setenv("CROSSGRAPH_API_TOKEN", "api-token")
    monkeypatch.setenv("CROSSGRAPH_WEBHOOK_SECRET", "hook-secret")
    with TestClient(create_http_app()) as client:
        denied = client.post("/reindex", json={})
        api = client.post("/reindex", json={}, headers={"Authorization": "Bearer api-token"})
        hook = client.post("/reindex", json={}, headers={"Authorization": "Bearer hook-secret"})
        webhook = client.post(
            "/webhooks/git",
            json={"repository": {"name": "frontend"}},
            headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": "sha256=deadbeef"},
        )
    assert denied.status_code == 401
    assert api.status_code == 200, api.text
    assert hook.status_code == 200, hook.text
    assert webhook.status_code == 401


def test_cli_refuses_unauthenticated_non_loopback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("CROSSGRAPH_API_TOKEN", raising=False)
    monkeypatch.delenv("CROSSGRAPH_API_TOKENS", raising=False)
    result = runner.invoke(
        app,
        [
            "serve",
            "--transport",
            "http",
            "--host",
            "0.0.0.0",
            "--port",
            "8765",
            "--workspace",
            str(tmp_path),
        ],
    )
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.exit_code == 1
    assert "Refusing to start" in combined
    assert "CROSSGRAPH_API_TOKEN" in combined
    assert "--allow-unauthenticated" in combined


def test_serve_help_lists_unauthenticated_flag() -> None:
    result = runner.invoke(app, ["serve", "--help"])
    assert result.exit_code == 0
    help_text = result.stdout.replace("\n", "").replace(" ", "")
    assert "allow-unauthenticated" in help_text
