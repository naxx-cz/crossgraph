"""Go backend extractors for Gin, Echo, Fiber, Chi, net/http, HTTP clients, and SQL/ORM."""

from __future__ import annotations

import re

from crossgraph.extract.backends.emit import (
    emit_client,
    emit_endpoint,
    emit_sql_snippets,
    emit_table,
    first_string_arg,
    join_prefix,
    line_of,
)
from crossgraph.extract.base import Extraction, FileContext

GO_GROUP = re.compile(
    r"""(?P<name>[A-Za-z_][\w]*)\s*:?=\s*(?P<parent>[A-Za-z_][\w]*)\s*\.\s*Group\(\s*[\"'](?P<prefix>[^\"']+)[\"']""",
)
GO_ROUTE_BLOCK = re.compile(
    r"""(?P<parent>[A-Za-z_][\w]*)\s*\.\s*Route\(\s*[\"'](?P<prefix>[^\"']+)[\"']\s*,""",
)
GO_VERB = re.compile(
    r"""(?P<obj>[A-Za-z_][\w]*)\s*\.\s*(?P<verb>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|Get|Post|Put|Patch|Delete|Head|Options|Any|ALL|All)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
GO_HANDLE = re.compile(
    r"""(?:(?P<obj>http|mux|[A-Za-z_][\w]*)\s*\.\s*)?(?:HandleFunc|Handle)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
GO_HTTP_VERB = re.compile(
    r"""\bhttp\.(?P<verb>Get|Post|Head|PostForm)\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)
GO_NEW_REQUEST = re.compile(
    r"""http\.NewRequest(?:WithContext)?\(\s*(?:[^,\n]+,\s*)?[\"'](?P<method>[A-Za-z]+)[\"']\s*,\s*(?P<url_expr>[^,]+)""",
)
GO_RESTY = re.compile(
    r"""\.\s*R\(\)\s*\.\s*(?P<verb>Get|Post|Put|Patch|Delete|Head|Options)\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)
GO_CLIENT_DO = re.compile(
    r"""(?P<obj>client|httpClient|http_client)\s*\.\s*(?P<verb>Get|Post|Head)\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)
GORM_TABLE_NAME = re.compile(
    r"""func\s*\(\s*[A-Za-z_][\w]*\s+\*?(?P<model>[A-Za-z_][\w]*)\s*\)\s*TableName\(\)\s*string\s*\{\s*return\s*[\"'](?P<table>[^\"']+)[\"']""",
)
GORM_TABLE = re.compile(r"""\.\s*Table\(\s*[\"'](?P<table>[^\"']+)[\"']""")
GO_SQL_CALL = re.compile(
    r"""\.\s*(?:Query|QueryRow|QueryContext|QueryRowContext|Exec|ExecContext|Select|Get|NamedExec|NamedQuery|Raw)\s*\(\s*(?:[^,\n]+,\s*)?(?P<sql>(?:`[^`]*`|\"(?:\\.|[^\"])*\"))""",
    re.DOTALL,
)
SERVER_HINT = re.compile(
    r"""\b(?:gin-gonic/gin|gin\.|labstack/echo|echo\.|gofiber/fiber|fiber\.|go-chi/chi|chi\.|net/http|HandleFunc)\b"""
)
RESTY_HINT = re.compile(r"""\b(?:resty|go-resty)\b""")
GORM_HINT = re.compile(r"""\b(?:gorm|TableName|gorm\.io)\b""")


def extract_go_backend(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    prefixes = _go_prefixes(source)
    route_spans = _chi_route_spans(source, prefixes)
    _extract_go_routes(ctx, result, prefixes, route_spans)
    _extract_go_clients(ctx, result)
    _extract_go_orm(ctx, result)
    result.extend(_extract_go_sql(ctx))
    return result


def _go_prefixes(source: str) -> dict[str, str]:
    prefixes: dict[str, str] = {}
    for match in GO_GROUP.finditer(source):
        parent = match.group("parent")
        prefixes[match.group("name")] = join_prefix(prefixes.get(parent, ""), match.group("prefix"))
    return prefixes


def _chi_route_spans(source: str, prefixes: dict[str, str]) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for match in GO_ROUTE_BLOCK.finditer(source):
        brace = source.find("{", match.end())
        if brace < 0:
            continue
        end = _matching_brace(source, brace)
        if end < 0:
            continue
        parent_prefix = prefixes.get(match.group("parent"), "")
        spans.append((brace, end, join_prefix(parent_prefix, match.group("prefix"))))
    return spans


def _matching_brace(source: str, open_index: int) -> int:
    depth = 0
    for index in range(open_index, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _extract_go_routes(
    ctx: FileContext,
    result: Extraction,
    prefixes: dict[str, str],
    spans: list[tuple[int, int, str]],
) -> None:
    source = ctx.source
    if not SERVER_HINT.search(source) and ".GET(" not in source and ".Get(" not in source:
        return
    framework = _go_framework(source)
    for match in GO_VERB.finditer(source):
        obj = match.group("obj")
        path = match.group("path")
        if obj.lower() in {"http", "client", "httpclient", "http_client"}:
            continue
        if "://" in path or path.startswith("http"):
            continue
        prefix = prefixes.get(obj, "")
        for start, end, route_prefix in spans:
            if start <= match.start() <= end:
                prefix = join_prefix(route_prefix, prefix)
        method = match.group("verb")
        if method.lower() in {"any", "all"}:
            method = "ANY"
        emit_endpoint(result, ctx, method, join_prefix(prefix, path), match.start(), framework)
    for match in GO_HANDLE.finditer(source):
        raw = match.group("path")
        method = "ANY"
        path = raw
        parts = raw.split(None, 1)
        if len(parts) == 2 and parts[0].upper() in {
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "HEAD",
            "OPTIONS",
        }:
            method = parts[0].upper()
            path = parts[1]
        emit_endpoint(result, ctx, method, path, match.start(), "net/http")


def _go_framework(source: str) -> str:
    if "gin-gonic" in source or "gin." in source:
        return "gin"
    if "labstack/echo" in source or "echo." in source:
        return "echo"
    if "gofiber/fiber" in source or "fiber." in source:
        return "fiber"
    if "go-chi/chi" in source or "chi." in source:
        return "chi"
    return "go"


def _extract_go_clients(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in GO_HTTP_VERB.finditer(source):
        verb = match.group("verb")
        method = "POST" if verb in {"Post", "PostForm"} else verb.upper()
        emit_client(result, ctx, method, match.group("url"), match.start(), "go-http")
    for match in GO_NEW_REQUEST.finditer(source):
        url = first_string_arg(match.group("url_expr")) or match.group("url_expr").strip().strip("\"'")
        emit_client(result, ctx, match.group("method"), url, match.start(), "go-http")
    for match in GO_CLIENT_DO.finditer(source):
        emit_client(result, ctx, match.group("verb"), match.group("url"), match.start(), "go-http")
    if RESTY_HINT.search(source) or ".R()" in source:
        for match in GO_RESTY.finditer(source):
            emit_client(result, ctx, match.group("verb"), match.group("url"), match.start(), "resty")


def _extract_go_orm(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in GORM_TABLE_NAME.finditer(source):
        emit_table(result, ctx, match.group("table"), match.start(), "gorm")
    if GORM_HINT.search(source) or ".Table(" in source:
        for match in GORM_TABLE.finditer(source):
            emit_table(result, ctx, match.group("table"), match.start(), "gorm")


def _extract_go_sql(ctx: FileContext) -> Extraction:
    source = ctx.source
    snippets: list[tuple[str, int]] = []
    for match in GO_SQL_CALL.finditer(source):
        sql = first_string_arg(match.group("sql")) or match.group("sql")
        snippets.append((sql, line_of(source, match.start())))
    return emit_sql_snippets(ctx, snippets)
