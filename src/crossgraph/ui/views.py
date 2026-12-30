"""Jinja views and static assets for the read-only CrossGraph web UI."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from crossgraph.http_auth import (
    COOKIE_NAME,
    configured_api_tokens,
    token_matches,
)

UI_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = UI_DIR / "templates"
STATIC_DIR = UI_DIR / "static"
COOKIE_MAX_AGE = 60 * 60 * 12

_UI_ENABLED = True

_ENV = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(enabled_extensions=("html", "xml"), default_for_string=True),
)


def configure_ui(enabled: bool = True) -> None:
    global _UI_ENABLED
    _UI_ENABLED = bool(enabled)


def ui_enabled() -> bool:
    return _UI_ENABLED


def resolve_ui_enabled(
    *,
    cli_no_ui: bool = False,
    config_enabled: bool | None = None,
) -> bool:
    if cli_no_ui:
        return False
    raw = os.environ.get("CROSSGRAPH_UI")
    if raw is not None and raw.strip() != "":
        return raw.strip().lower() not in {"0", "false", "no", "off"}
    if config_enabled is not None:
        return bool(config_enabled)
    return True


def render_template(name: str, **context: Any) -> str:
    template = _ENV.get_template(name)
    return template.render(**context)


def register_http_ui(mcp: Any) -> None:
    """Attach /ui routes to the FastMCP HTTP app."""

    @mcp.custom_route("/favicon.ico", methods=["GET"])
    async def favicon(_request: Request) -> Response:
        target = STATIC_DIR / "favicon.svg"
        if not target.is_file():
            return Response(status_code=404)
        return Response(target.read_bytes(), media_type="image/svg+xml")

    @mcp.custom_route("/ui", methods=["GET"])
    async def ui_home(request: Request) -> Response:
        disabled = _disabled_response()
        if disabled is not None:
            return disabled
        return HTMLResponse(
            render_template(
                "index.html",
                auth_required=bool(configured_api_tokens()),
                workspace_name=_workspace_name(),
            )
        )

    @mcp.custom_route("/ui/login", methods=["GET", "POST"])
    async def ui_login(request: Request) -> Response:
        disabled = _disabled_response()
        if disabled is not None:
            return disabled
        tokens = configured_api_tokens()
        if not tokens:
            return RedirectResponse("/ui", status_code=303)
        error = ""
        if request.method == "POST":
            form = await request.form()
            provided = str(form.get("token") or "").strip()
            if provided and token_matches(provided, tokens):
                response = RedirectResponse("/ui", status_code=303)
                response.set_cookie(
                    COOKIE_NAME,
                    provided,
                    httponly=True,
                    samesite="lax",
                    secure=request.url.scheme == "https",
                    max_age=COOKIE_MAX_AGE,
                    path="/",
                )
                return response
            error = "Invalid API token."
        return HTMLResponse(render_template("login.html", error=error), status_code=401 if error else 200)

    @mcp.custom_route("/ui/logout", methods=["POST"])
    async def ui_logout(_request: Request) -> Response:
        disabled = _disabled_response()
        if disabled is not None:
            return disabled
        response = RedirectResponse("/ui/login", status_code=303)
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @mcp.custom_route("/ui/static/{asset_path:path}", methods=["GET"])
    async def ui_static(request: Request) -> Response:
        disabled = _disabled_response()
        if disabled is not None:
            return disabled
        relative = str(request.path_params.get("asset_path") or "")
        target = (STATIC_DIR / relative).resolve()
        if STATIC_DIR not in target.parents and target != STATIC_DIR:
            return Response("Not found", status_code=404)
        if not target.is_file():
            return Response("Not found", status_code=404)
        media = _media_type(target)
        return Response(target.read_bytes(), media_type=media)


def _disabled_response() -> Response | None:
    if _UI_ENABLED:
        return None
    return HTMLResponse("CrossGraph UI is disabled.", status_code=404)


def _workspace_name() -> str:
    try:
        from crossgraph.mcp_server import _runtime_config

        return _runtime_config().name
    except Exception:
        return "workspace"


def _media_type(path: Path) -> str:
    suffix = path.suffix.lower()
    return {
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".png": "image/png",
        ".txt": "text/plain; charset=utf-8",
        ".map": "application/json",
    }.get(suffix, "application/octet-stream")
