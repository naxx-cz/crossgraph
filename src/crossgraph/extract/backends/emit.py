"""Shared helpers for backend HTTP, ORM table, and SQL snippet emission."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, looks_like_http_target
from crossgraph.extract.sql import extract_sql_snippets
from crossgraph.http_paths import join_http_paths
from crossgraph.ids import db_table_id, file_id, normalize_table_name
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

STRING_ARG = re.compile(
    r"""(?P<prefix>@|\$@|@\$|\$)?(?P<quote>\"\"\"|'''|\"|'|`)(?P<body>(?:\\.|(?!(?P=quote)).)*?)(?P=quote)""",
    re.DOTALL,
)
SQL_HINT = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE|JOIN|MERGE|WITH)\b",
    re.IGNORECASE,
)


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def join_prefix(prefix: str | None, path: str | None) -> str:
    return join_http_paths(prefix, path)


def emit_endpoint(
    result: Extraction,
    ctx: FileContext,
    method: str,
    path: str,
    index: int,
    framework: str,
) -> Node:
    return add_endpoint(result, ctx, method, path, line_of(ctx.source, index), framework)


def emit_client(
    result: Extraction,
    ctx: FileContext,
    method: str,
    url: str,
    index: int,
    client: str,
) -> Node | None:
    cleaned = _clean_url(url)
    if not cleaned:
        return None
    if not looks_like_http_target(cleaned) and "/" not in cleaned:
        return None
    return add_client_call(result, ctx, method, cleaned, line_of(ctx.source, index), client)


def emit_table(
    result: Extraction,
    ctx: FileContext,
    table: str,
    index: int,
    orm: str,
) -> Node | None:
    name = table.strip().strip("\"'`[]")
    if not name:
        return None
    normalized = normalize_table_name(name)
    node = Node(
        id=db_table_id(normalized),
        kind=NodeKind.DB_TABLE,
        name=normalized.split(".")[-1],
        qualified_name=normalized,
        extra={"orm": True, "orm_kind": orm, "line": line_of(ctx.source, index)},
    )
    result.nodes.append(node)
    result.edges.append(
        Edge(
            src=file_id(ctx.repo, ctx.relative_path),
            dst=node.id,
            kind=EdgeKind.DEFINES,
            extra={"line": line_of(ctx.source, index), "orm": orm},
        )
    )
    return node


def emit_sql_snippets(ctx: FileContext, snippets: list[tuple[str, int]]) -> Extraction:
    cleaned: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    for sql, line in snippets:
        text = _sanitize_sql(sql)
        if not text or not SQL_HINT.search(text):
            continue
        key = (text, line)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append((text, line))
    if not cleaned:
        return Extraction()
    return extract_sql_snippets(ctx, cleaned)


def first_string_arg(fragment: str) -> str | None:
    match = STRING_ARG.search(fragment)
    if not match:
        return None
    return _unescape(match.group("body"))


def iter_string_literals(source: str) -> list[tuple[str, int]]:
    values: list[tuple[str, int]] = []
    for match in STRING_ARG.finditer(source):
        values.append((_unescape(match.group("body")), match.start()))
    return values


def _clean_url(url: str) -> str:
    value = url.strip()
    if value.startswith(("f", "F", "r", "R")) and len(value) > 1 and value[1] in {"'", '"'}:
        value = value[1:]
    if len(value) >= 2 and value[0] in {"'", '"', "`"} and value[-1] == value[0]:
        value = value[1:-1]
    return value.strip()


def _unescape(value: str) -> str:
    return (
        value.replace(r"\"", '"')
        .replace(r"\'", "'")
        .replace(r"\\", "\\")
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
    )


def _sanitize_sql(sql: str) -> str:
    cleaned = sql.strip().rstrip(";")
    cleaned = re.sub(r"%\([^)]+\)s", "?", cleaned)
    cleaned = re.sub(r"%s", "?", cleaned)
    cleaned = re.sub(r":[A-Za-z_][\w]*", "?", cleaned)
    cleaned = re.sub(r"@[A-Za-z_][\w]*", "?", cleaned)
    cleaned = re.sub(r"\$\d+", "?", cleaned)
    cleaned = re.sub(r"\{[^{}]+\}", "?", cleaned)
    return cleaned
