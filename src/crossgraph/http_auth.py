"""Shared HTTP authentication for MCP, webhooks, JSON API, and UI routes."""

from __future__ import annotations

import hmac
import ipaddress
import logging
import os
import sys
from collections.abc import Iterable, Sequence

from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOGGER = logging.getLogger("crossgraph.http_auth")

PUBLIC_PATHS = frozenset({"/health", "/ready", "/ui/login", "/favicon.ico"})
PUBLIC_PREFIXES = ("/ui/static/",)
WEBHOOK_PATHS = frozenset({"/webhooks/git"})
OPERATOR_PATHS = frozenset({"/reindex", "/import-scip"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
COOKIE_NAME = "crossgraph_token"

_CONFIG_TOKENS: tuple[str, ...] = ()


class HttpAuthError(ValueError):
    """Raised when the HTTP server refuses to start with the current auth settings."""


def configure_config_tokens(tokens: Sequence[str] | None) -> None:
    """Remember API tokens loaded from crossgraph.yaml for request-time checks."""
    global _CONFIG_TOKENS
    _CONFIG_TOKENS = tuple(_normalize_tokens(tokens or ()))


def split_token_values(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def env_api_tokens() -> list[str]:
    tokens: list[str] = []
    tokens.extend(split_token_values(os.environ.get("CROSSGRAPH_API_TOKEN")))
    tokens.extend(split_token_values(os.environ.get("CROSSGRAPH_API_TOKENS")))
    return _normalize_tokens(tokens)


def configured_api_tokens(config_tokens: Sequence[str] | None = None) -> list[str]:
    """Return API tokens from the environment, then optional config tokens.

    Environment values win for rotation: both sources are accepted so an old
    config token and a new env token can overlap during a rollout.
    """
    tokens = env_api_tokens()
    extra = config_tokens if config_tokens is not None else _CONFIG_TOKENS
    tokens.extend(_normalize_tokens(extra))
    return _normalize_tokens(tokens)


def webhook_secret() -> str:
    return os.environ.get("CROSSGRAPH_WEBHOOK_SECRET", "").strip()


def token_matches(provided: str, expected: Iterable[str]) -> bool:
    matched = False
    for candidate in expected:
        if _secure_equals(provided, candidate):
            matched = True
    return matched


def extract_bearer(request: Request) -> str:
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def extract_operator_token(request: Request) -> str:
    header_token = (
        request.headers.get("x-crossgraph-token")
        or request.headers.get("x-webhook-secret")
        or ""
    )
    return header_token.strip() or extract_bearer(request)


def extract_cookie_token(request: Request) -> str:
    return (request.cookies.get(COOKIE_NAME) or "").strip()


def is_loopback_host(host: str) -> bool:
    value = host.strip().lower()
    if value in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(value.strip("[]")).is_loopback
    except ValueError:
        return False


def path_requires_api_token(path: str) -> bool:
    normalized = path.rstrip("/") or "/"
    if normalized in PUBLIC_PATHS or path in PUBLIC_PATHS:
        return False
    if any(path.startswith(prefix) or normalized.startswith(prefix.rstrip("/")) for prefix in PUBLIC_PREFIXES):
        return False
    return not (normalized in WEBHOOK_PATHS or path in WEBHOOK_PATHS)


def unauthorized_response(detail: str = "Missing or invalid bearer token.") -> JSONResponse:
    return JSONResponse(
        {"status": "error", "detail": detail},
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )


def check_api_token(request: Request, tokens: Sequence[str] | None = None) -> JSONResponse | None:
    expected = list(tokens) if tokens is not None else configured_api_tokens()
    if not expected:
        return None
    provided = extract_bearer(request) or extract_operator_token(request) or extract_cookie_token(request)
    if not provided or not token_matches(provided, expected):
        return unauthorized_response()
    return None


class ApiTokenMiddleware:
    """Enforce bearer tokens on /mcp, /api, and /ui routes.

    Health probes stay open. Git webhook delivery stays on HMAC / GitLab token
    checks so GitHub and GitLab do not need the MCP API token.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path") or ""
        tokens = configured_api_tokens()
        if tokens and path_requires_api_token(path):
            request = Request(scope, receive)
            error = check_api_token(request, tokens)
            normalized = path.rstrip("/") or "/"
            if error is not None and normalized in OPERATOR_PATHS:
                secret = webhook_secret()
                provided = extract_operator_token(request)
                if secret and provided and token_matches(provided, [secret]):
                    error = None
            if error is not None:
                if _wants_ui_login(path):
                    redirect = RedirectResponse("/ui/login", status_code=303)
                    await redirect(scope, receive, send)
                    return
                await error(scope, receive, send)
                return
        await self.app(scope, receive, send)


def api_token_middleware() -> list[Middleware]:
    return [Middleware(ApiTokenMiddleware)]


def prepare_http_auth(
    *,
    host: str,
    allow_unauthenticated: bool = False,
    config_tokens: Sequence[str] | None = None,
) -> list[str]:
    """Validate HTTP auth settings, emit warnings, and return the active tokens."""
    configure_config_tokens(config_tokens)
    tokens = configured_api_tokens()
    secret = webhook_secret()
    if not secret:
        _warn(
            "CROSSGRAPH_WEBHOOK_SECRET is not set. POST /webhooks/git accepts "
            "unsigned deliveries, and POST /reindex plus POST /import-scip stay "
            "open unless CROSSGRAPH_API_TOKEN is configured. Set a webhook secret "
            "before exposing this server beyond a trusted network."
        )
    if tokens:
        LOGGER.info("HTTP API token authentication is enabled for /mcp.")
        return tokens
    if is_loopback_host(host):
        _warn(
            f"No CROSSGRAPH_API_TOKEN is configured. /mcp is open on loopback host {host}. "
            "Set CROSSGRAPH_API_TOKEN before binding to a non-loopback address."
        )
        return tokens
    if allow_unauthenticated:
        _warn(
            f"No CROSSGRAPH_API_TOKEN is configured and the server is binding to {host}. "
            "/mcp is reachable without authentication because --allow-unauthenticated "
            "was passed. Anyone who can reach this port can query the code graph."
        )
        return tokens
    raise HttpAuthError(
        f"Refusing to start an unauthenticated HTTP server on non-loopback host {host}. "
        "Set CROSSGRAPH_API_TOKEN (comma-separated values are accepted for rotation), "
        "bind to 127.0.0.1, or pass --allow-unauthenticated if this listener is already "
        "protected by a private network or authenticating proxy."
    )


def _wants_ui_login(path: str) -> bool:
    normalized = path.rstrip("/") or "/"
    return normalized == "/ui" or path.startswith("/ui/")


def _normalize_tokens(tokens: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for token in tokens:
        value = str(token).strip()
        if not value or value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


def _secure_equals(left: str, right: str) -> bool:
    if len(left) != len(right):
        return False
    return hmac.compare_digest(left, right)


def _warn(message: str) -> None:
    banner = (
        "\n"
        "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!\n"
        f"CROSSGRAPH SECURITY WARNING: {message}\n"
        "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!\n"
    )
    print(banner, file=sys.stderr, flush=True)
    LOGGER.warning(message)
