"""Micronaut HTTP server and client extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, line_of
from crossgraph.extract.jvm.config import load_application_properties, resolve_placeholders
from crossgraph.extract.jvm.spring import parse_annotation_args
from crossgraph.http_paths import join_http_paths

MICRONAUT_METHODS = {
    "Get": "GET",
    "Post": "POST",
    "Put": "PUT",
    "Patch": "PATCH",
    "Delete": "DELETE",
    "Head": "HEAD",
    "Options": "OPTIONS",
}
HTTP_CLIENT_CALL = re.compile(
    r"""(?:httpClient|HttpClient|client)\s*\.\s*(?:toBlocking\(\)\s*\.\s*)?(?P<verb>exchange|retrieve)\s*\(""",
)
REQUEST_FACTORY = re.compile(
    r"""HttpRequest\s*\.\s*(?P<verb>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s*\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)
STRING_URL = re.compile(r"""[\"']((?:https?://)?/?[A-Za-z0-9_.:${}/{}?-]+)[\"']""")


def extract_micronaut_http(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_micronaut(source):
        return
    properties = load_application_properties(ctx.repo_root)
    controller_args = _first_annotation_args(source, "Controller")
    client_args = _first_annotation_args(source, "Client")
    is_client = client_args is not None
    is_controller = controller_args is not None
    prefixes = _paths_from_args(controller_args or "", properties) or [""]
    client_base = _client_base(client_args or "", properties)
    context_path = _context_path(properties)

    for name, args, start in _iter_mapping_annotations(source):
        method = MICRONAUT_METHODS.get(name)
        if method is None:
            continue
        method_paths = _paths_from_args(args, properties) or [""]
        line = line_of(source, start)
        for prefix in prefixes if is_controller and not is_client else [""]:
            for path in method_paths:
                full = join_http_paths(prefix, path)
                if is_client:
                    add_client_call(
                        result,
                        ctx,
                        method,
                        _join_client_url(client_base, full),
                        line,
                        "micronaut-client",
                    )
                elif is_controller:
                    if context_path:
                        full = join_http_paths(context_path, full)
                    add_endpoint(result, ctx, method, full, line, "micronaut")

    for match in REQUEST_FACTORY.finditer(source):
        add_client_call(
            result,
            ctx,
            match.group("verb"),
            resolve_placeholders(match.group("url"), properties),
            line_of(source, match.start()),
            "micronaut-httpclient",
        )
    for match in HTTP_CLIENT_CALL.finditer(source):
        window = source[match.end() : match.end() + 240]
        url_match = STRING_URL.search(window)
        request_match = REQUEST_FACTORY.search(window)
        if request_match:
            add_client_call(
                result,
                ctx,
                request_match.group("verb"),
                resolve_placeholders(request_match.group("url"), properties),
                line_of(source, match.start()),
                "micronaut-httpclient",
            )
            continue
        if not url_match:
            continue
        add_client_call(
            result,
            ctx,
            "GET",
            resolve_placeholders(url_match.group(1), properties),
            line_of(source, match.start()),
            "micronaut-httpclient",
        )


def _looks_like_micronaut(source: str) -> bool:
    return (
        "io.micronaut" in source
        or "@Client" in source
        or ("@Controller" in source and any(f"@{name}" in source for name in MICRONAUT_METHODS))
    )


def _context_path(properties: dict[str, str]) -> str:
    for key in ("micronaut.server.context-path", "micronaut.server.contextPath"):
        value = properties.get(key, "").strip()
        if value:
            return value
    return ""


def _first_annotation_args(source: str, name: str) -> str | None:
    spans = _annotation_spans(source, name)
    return spans[0][0] if spans else None


def _iter_mapping_annotations(source: str) -> list[tuple[str, str, int]]:
    found: list[tuple[str, str, int]] = []
    for name in MICRONAUT_METHODS:
        for args, start in _annotation_spans(source, name):
            found.append((name, args, start))
    found.sort(key=lambda item: item[2])
    return found


def _annotation_spans(source: str, name: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    needle = f"@{name}"
    start = 0
    while True:
        index = source.find(needle, start)
        if index < 0:
            break
        after = index + len(needle)
        if after < len(source) and (source[after].isalnum() or source[after] == "_"):
            start = after
            continue
        cursor = after
        while cursor < len(source) and source[cursor].isspace():
            cursor += 1
        args = ""
        end = cursor
        if cursor < len(source) and source[cursor] == "(":
            close = _matching_paren(source, cursor)
            if close < 0:
                start = after
                continue
            args = source[cursor + 1 : close]
            end = close + 1
        found.append((args, index))
        start = end
    return found


def _matching_paren(source: str, open_index: int) -> int:
    depth = 0
    in_string: str | None = None
    escape = False
    for index in range(open_index, len(source)):
        char = source[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == in_string:
                in_string = None
            continue
        if char in {'"', "'"}:
            in_string = char
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _paths_from_args(args: str, properties: dict[str, str]) -> list[str]:
    parsed = parse_annotation_args(args)
    values: list[str] = []
    for key in ("uris", "uri", "value", "path"):
        if key in parsed.named:
            raw = parsed.named[key]
            values.extend(raw if isinstance(raw, list) else [raw])
            break
    if not values and parsed.positional:
        raw = parsed.positional[0]
        values.extend(raw if isinstance(raw, list) else [raw])
    return [resolve_placeholders(item, properties) for item in values if item]


def _client_base(args: str, properties: dict[str, str]) -> str:
    parsed = parse_annotation_args(args)
    client_id = ""
    for key in ("id", "value"):
        raw = parsed.named.get(key)
        if isinstance(raw, str) and raw:
            client_id = resolve_placeholders(raw, properties)
            break
    path = ""
    if not client_id and parsed.positional:
        raw = parsed.positional[0]
        if isinstance(raw, str) and raw and not raw.startswith("/") and "://" not in raw:
            client_id = resolve_placeholders(raw, properties)
        elif isinstance(raw, str) and raw:
            path = resolve_placeholders(raw, properties)
    raw_path = parsed.named.get("path")
    if isinstance(raw_path, str) and raw_path:
        path = resolve_placeholders(raw_path, properties)
    url = ""
    if client_id:
        url = properties.get(f"micronaut.http.services.{client_id}.url", "")
        if not path:
            path = properties.get(f"micronaut.http.services.{client_id}.path", "")
    if url and path:
        return url.rstrip("/") + "/" + path.lstrip("/")
    return url or path


def _join_client_url(base: str, path: str) -> str:
    if not base:
        return path or "/"
    if not path or path == "/":
        return base
    if "://" in base:
        return base.rstrip("/") + "/" + path.lstrip("/")
    return join_http_paths(base, path)
