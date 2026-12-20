"""Elasticsearch / OpenSearch extractors for Java, Kotlin, Python, JS/TS, and Go."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.datastores.emit import add_elasticsearch, line_of
from crossgraph.extract.datastores.keys import (
    call_args_at,
    collect_string_bindings,
    first_stringish_arg,
    object_string_field,
    resolve_key_expr,
)
from crossgraph.ids import file_id

ES_HINT = re.compile(
    r"""elasticsearch|opensearch|ElasticsearchClient|RestHighLevelClient|esClient|WithIndex""",
    re.IGNORECASE,
)

JAVA_DOCUMENT = re.compile(
    r"""@Document\s*\(\s*[^)]*indexName\s*=\s*[\"'](?P<index>[^\"']+)[\"']""",
)
JAVA_INDEX_CALL = re.compile(
    r"""\.index\s*\(\s*(?P<expr>(?:\"[^\"]+\"|'[^']+'|[A-Za-z_][\w.]*))\s*\)""",
)
ES_METHOD = re.compile(
    r"""(?P<recv>(?:[A-Za-z_][\w]*\s*\.\s*)*[A-Za-z_][\w]*)\s*\.\s*(?P<method>index|search|update|delete|get|bulk|msearch|Index|Search|Update|Delete|Get)\s*\(""",
)
GO_WITH_INDEX = re.compile(
    r"""WithIndex\s*\(\s*(?P<expr>(?:\"[^\"]+\"|'[^']+'|[A-Za-z_][\w.]*))\s*\)""",
)
GO_INDEX = re.compile(
    r"""\.Index\s*\(\s*(?P<expr>(?:\"[^\"]+\"|'[^']+'|[A-Za-z_][\w.]*))\s*,""",
)

WRITE_METHODS = {"index", "update", "delete", "bulk"}
READ_METHODS = {"search", "get", "msearch"}


def extract_elasticsearch(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    document_hit = bool(JAVA_DOCUMENT.search(source))
    if not ES_HINT.search(source) and not document_hit:
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    bindings = collect_string_bindings(source)
    extra = {"store": "elasticsearch"}

    for match in JAVA_DOCUMENT.finditer(source):
        index = match.group("index")
        line = line_of(source, match.start())
        add_elasticsearch(result, owner, index, "read", line, extra={**extra, "mapping": True})
        add_elasticsearch(result, owner, index, "write", line, extra={**extra, "mapping": True})

    if ctx.language in {"java", "kotlin"}:
        for match in JAVA_INDEX_CALL.finditer(source):
            index = resolve_key_expr(match.group("expr"), bindings=bindings)
            if not index:
                continue
            role = _java_role(source, match.start())
            add_elasticsearch(
                result,
                owner,
                index,
                role,
                line_of(source, match.start()),
                extra=extra,
            )

    skip_go_ctx = False
    for match in ES_METHOD.finditer(source):
        method = match.group("method")
        method_l = method.lower()
        recv = re.sub(r"\s+", "", match.group("recv") or "").lower()
        if not _looks_like_es(recv, source):
            continue
        args = call_args_at(source, match.end() - 1)
        index = _index_from_args(args, bindings, language=ctx.language)
        if not index and ctx.language == "go" and method_l == "index":
            index = first_stringish_arg(args, skip_context=skip_go_ctx, bindings=bindings)
        if not index:
            continue
        role = "write" if method_l in WRITE_METHODS else "read"
        add_elasticsearch(
            result,
            owner,
            index,
            role,
            line_of(source, match.start()),
            extra={**extra, "method": method},
        )

    if ctx.language == "go":
        for match in GO_WITH_INDEX.finditer(source):
            index = resolve_key_expr(match.group("expr"), bindings=bindings)
            if index:
                add_elasticsearch(
                    result,
                    owner,
                    index,
                    "read",
                    line_of(source, match.start()),
                    extra=extra,
                )
        for match in GO_INDEX.finditer(source):
            index = resolve_key_expr(match.group("expr"), bindings=bindings)
            if index:
                add_elasticsearch(
                    result,
                    owner,
                    index,
                    "write",
                    line_of(source, match.start()),
                    extra=extra,
                )
    return result


def _looks_like_es(recv: str, source: str) -> bool:
    leaf = recv.split(".")[-1]
    if any(token in leaf for token in ("elastic", "es", "opensearch", "client")):
        return True
    return bool(ES_HINT.search(source))


def _index_from_args(args: list[str], bindings: dict[str, str], *, language: str | None) -> str:
    named = first_stringish_arg(args, bindings=bindings, names=("index", "Index"))
    if named:
        return named
    if args:
        field = object_string_field(args[0], "index", "Index")
        if field:
            return resolve_key_expr(field, bindings=bindings)
        if language == "go":
            return first_stringish_arg(args, bindings=bindings)
        # Python keyword-style already handled; positional index= is in named.
        if "index" in args[0]:
            field = object_string_field("{" + args[0] + "}", "index")
            if field:
                return resolve_key_expr(field, bindings=bindings)
    for arg in args:
        if "index" in arg:
            field = object_string_field(arg if arg.strip().startswith("{") else "{" + arg + "}", "index")
            if field:
                resolved = resolve_key_expr(field, bindings=bindings)
                if resolved:
                    return resolved
            resolved = first_stringish_arg([arg], bindings=bindings, names=("index",))
            if resolved:
                return resolved
    return ""


def _java_role(source: str, index: int) -> str:
    prefix = source[max(0, index - 80) : index].lower()
    if any(token in prefix for token in ("search", "get", "msearch", "exists")):
        return "read"
    return "write"
