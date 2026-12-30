from __future__ import annotations

import re
from pathlib import Path

from starlette.testclient import TestClient
from typer.testing import CliRunner

from crossgraph.cli import app
from crossgraph.config import load_config, parse_config
from crossgraph.http_auth import COOKIE_NAME, configure_config_tokens
from crossgraph.mcp_server import configure_runtime, create_http_app
from crossgraph.scanner import scan_workspace
from crossgraph.ui.views import configure_ui, render_template

FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"
runner = CliRunner()


def _prepare(tmp_path: Path, monkeypatch=None) -> None:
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
    configure_ui(True)
    if monkeypatch is not None:
        monkeypatch.delenv("CROSSGRAPH_API_TOKEN", raising=False)
        monkeypatch.delenv("CROSSGRAPH_API_TOKENS", raising=False)
        monkeypatch.delenv("CROSSGRAPH_UI", raising=False)


def test_ui_serves_html_and_vendored_assets(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        page = client.get("/ui")
        css = client.get("/ui/static/ui.css")
        script = client.get("/ui/static/ui.js")
        cytoscape = client.get("/ui/static/cytoscape.min.js")
        traversal = client.get("/ui/static/../views.py")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "CrossGraph" in page.text
    assert "Repositories" in page.text
    assert css.status_code == 200
    assert script.status_code == 200
    assert "textContent" in script.text
    assert cytoscape.status_code == 200
    assert b"Cytoscape" in cytoscape.content[:200] or b"cytoscape" in cytoscape.content[:400]
    assert traversal.status_code == 404


def test_ui_and_api_require_auth_and_login_sets_httponly_cookie(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path)
    monkeypatch.setenv("CROSSGRAPH_API_TOKEN", "ui-secret")
    with TestClient(create_http_app()) as client:
        denied_ui = client.get("/ui", follow_redirects=False)
        denied_api = client.get("/api/repos")
        login_page = client.get("/ui/login")
        bad = client.post("/ui/login", data={"token": "wrong"}, follow_redirects=False)
        good = client.post("/ui/login", data={"token": "ui-secret"}, follow_redirects=False)
        cookie = good.cookies.get(COOKIE_NAME)
        allowed_ui = client.get("/ui")
        allowed_api = client.get("/api/repos")
        static = client.get("/ui/static/ui.css")
    assert denied_ui.status_code == 303
    assert denied_ui.headers["location"] == "/ui/login"
    assert denied_api.status_code == 401
    assert login_page.status_code == 200
    assert "API token" in login_page.text
    assert bad.status_code == 401
    assert "Invalid API token." in bad.text
    assert good.status_code == 303
    assert cookie == "ui-secret"
    set_cookie = good.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "ui-secret" in set_cookie
    assert allowed_ui.status_code == 200
    assert allowed_api.status_code == 200
    assert static.status_code == 200


def test_ui_disabled_returns_404(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    configure_ui(False)
    with TestClient(create_http_app()) as client:
        page = client.get("/ui")
        api = client.get("/api/repos")
    configure_ui(True)
    assert page.status_code == 404
    assert api.status_code == 200


def test_templates_escape_html(tmp_path: Path) -> None:
    html = render_template("index.html", auth_required=False, workspace_name='<script>alert("xss")</script>')
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html
    login = render_template("login.html", error='<img src=x onerror=alert(1)>')
    assert "<img src=x" not in login
    assert "&lt;img src=x" in login


def test_ui_enabled_config_flag(tmp_path: Path) -> None:
    config = parse_config({"ui": {"enabled": False}}, workspace=tmp_path)
    assert config.ui_enabled is False
    default = parse_config({}, workspace=tmp_path)
    assert default.ui_enabled is True


def test_serve_help_includes_no_ui() -> None:
    result = runner.invoke(app, ["serve", "--help"])
    assert result.exit_code == 0
    plain = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    compact = re.sub(r"\s+", "", plain)
    assert "--no-ui" in compact
