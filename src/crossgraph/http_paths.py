"""HTTP path and method normalization for deterministic cross-repo matching."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_PARAM_PATTERNS = (
    # Simple ${id} templates are path variables. Dotted ${api.prefix} keys stay
    # intact so unresolved Spring placeholders remain visible and matchable.
    re.compile(r"\$\{[A-Za-z_][\w]*\}"),
    re.compile(r"(?<!\$)\{[^}]+\}"),
    re.compile(r":([A-Za-z_][\w]*)"),
    re.compile(r"<[^>]+>"),
    re.compile(r"\[[^\]]+\]"),
)
_TEMPLATE_INTERP = re.compile(r"\$\{[A-Za-z_][\w]*\}|\{[A-Za-z_][\w]*\}")


def extract_path(raw: str) -> str:
    """Return the path component from a URL, template, or bare path."""
    value = raw.strip().strip("'\"`")
    if not value:
        return "/"
    value = _TEMPLATE_INTERP.sub("{}", value)
    if "://" in value:
        parsed = urlparse(value)
        path = parsed.path or "/"
    else:
        path = value.split("?", 1)[0].split("#", 1)[0]
        # Drop obvious host prefixes such as inventory-service:8080/api
        if re.match(r"^[A-Za-z0-9_.-]+:\d+/", path):
            path = "/" + path.split("/", 1)[1]
    if not path.startswith("/"):
        path = "/" + path
    return path


def normalize_path(raw: str) -> str:
    path = extract_path(raw)
    for pattern in _PARAM_PATTERNS:
        path = pattern.sub("{}", path)
    path = re.sub(r"/+", "/", path)
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return path or "/"


def normalize_method(method: str | None) -> str:
    if not method:
        return "GET"
    value = method.strip().upper()
    if value in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
        return value
    return "GET"


def join_http_paths(prefix: str | None, path: str | None) -> str:
    left = (prefix or "").strip()
    right = (path or "").strip()
    if not left and not right:
        return "/"
    if not left:
        return extract_path(right)
    if not right:
        return extract_path(left)
    return extract_path(left.rstrip("/") + "/" + right.lstrip("/"))


def path_match_kind(client_path: str, endpoint_path: str) -> str | None:
    """Return the HTTP path matching rule, or None when the paths do not match."""
    left = normalize_path(client_path)
    right = normalize_path(endpoint_path)
    if left == right:
        return "exact"
    if _segments_match(left, right):
        return "param"
    # Allow a gateway/service prefix on either side when the suffix is specific.
    if left.endswith(right) and right.count("/") >= 2:
        return "suffix"
    if right.endswith(left) and left.count("/") >= 2:
        return "suffix"
    return None


def paths_match(client_path: str, endpoint_path: str) -> bool:
    return path_match_kind(client_path, endpoint_path) is not None


def _segments_match(left: str, right: str) -> bool:
    left_parts = [part for part in left.split("/") if part]
    right_parts = [part for part in right.split("/") if part]
    if not left_parts or len(left_parts) != len(right_parts):
        return False
    matched_param = False
    for left_part, right_part in zip(left_parts, right_parts, strict=True):
        if left_part == right_part:
            continue
        if left_part == "{}" or right_part == "{}":
            matched_param = True
            continue
        return False
    return matched_param


def methods_match(client_method: str | None, endpoint_method: str | None) -> bool:
    left = (client_method or "GET").upper()
    right = (endpoint_method or "GET").upper()
    if left in {"ANY", "*"} or right in {"ANY", "*"}:
        return True
    return left == right
