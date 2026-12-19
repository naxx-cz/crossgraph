"""GraphQL SDL schema and operation-document parsing."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.rpc.emit import add_graphql_edge, normalize_operation_type
from crossgraph.extract.rpc.textutil import line_of, matching_brace, strip_hash_comments
from crossgraph.models import EdgeKind

SCHEMA_SUFFIXES = {".graphql", ".gql", ".graphqls"}
TYPE_BLOCK = re.compile(
    r"\b(?:extend\s+)?type\s+(?P<name>Query|Mutation|Subscription)\b[^{]*\{",
)
FIELD = re.compile(r"(?P<name>[_A-Za-z][_0-9A-Za-z]*)\s*(?:\([^)]*\))?\s*:")
OPERATION = re.compile(
    r"\b(?P<kind>query|mutation|subscription)\b(?:\s+(?P<name>[_A-Za-z][_0-9A-Za-z]*))?"
    r"(?:\s*\([^)]*\))?\s*(?:@[^{]+)?\{",
    re.IGNORECASE,
)
SHORTHAND_QUERY = re.compile(r"(?:^|[^\w.])\{\s*(?P<first>[_A-Za-z][_0-9A-Za-z]*)")


def extract_graphql_schema(ctx: FileContext) -> Extraction:
    result = Extraction()
    suffix = ctx.path.suffix.lower()
    if suffix not in SCHEMA_SUFFIXES:
        return result
    source = strip_hash_comments(ctx.source)
    _extract_schema_types(ctx, source, result)
    _extract_operations(ctx, source, result, EdgeKind.GRAPHQL_CALLS)
    return result


def extract_graphql_operations(
    ctx: FileContext,
    source: str,
    result: Extraction,
    edge_kind: EdgeKind = EdgeKind.GRAPHQL_CALLS,
) -> None:
    _extract_operations(ctx, strip_hash_comments(source), result, edge_kind)


def _extract_schema_types(ctx: FileContext, source: str, result: Extraction) -> None:
    for match in TYPE_BLOCK.finditer(source):
        open_index = match.end() - 1
        close_index = matching_brace(source, open_index)
        if close_index == -1:
            continue
        body = source[open_index + 1 : close_index]
        operation_type = match.group("name")
        for field in _schema_fields(body):
            add_graphql_edge(
                result,
                ctx,
                operation_type,
                field,
                EdgeKind.GRAPHQL_DEFINES,
                line=line_of(source, open_index),
                extra={"schema": True},
            )


def _schema_fields(body: str) -> list[str]:
    fields: list[str] = []
    depth = 0
    i = 0
    while i < len(body):
        char = body[i]
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif depth == 0:
            if char in " \t\r\n,":
                i += 1
                continue
            match = FIELD.match(body, i)
            if match and (i == 0 or not (body[i - 1].isalnum() or body[i - 1] == "_")):
                name = match.group("name")
                if name not in {"true", "false", "null"}:
                    fields.append(name)
                i = match.end()
                continue
        i += 1
    # Fallback for compact one-line schemas if the scanner missed fields.
    if not fields:
        fields = [match.group("name") for match in FIELD.finditer(body)]
    return fields


def _extract_operations(
    ctx: FileContext,
    source: str,
    result: Extraction,
    edge_kind: EdgeKind,
) -> None:
    found = False
    for match in OPERATION.finditer(source):
        open_index = match.end() - 1
        close_index = matching_brace(source, open_index)
        if close_index == -1:
            continue
        body = source[open_index + 1 : close_index]
        kind = normalize_operation_type(match.group("kind"))
        for field in top_level_fields(body):
            add_graphql_edge(
                result,
                ctx,
                kind,
                field,
                edge_kind,
                line=line_of(source, match.start()),
            )
            found = True
    if found:
        return
    # Anonymous `{ field }` documents are queries when no named operation exists.
    if ctx.path.suffix.lower() in SCHEMA_SUFFIXES and "type Query" not in source:
        shorthand = SHORTHAND_QUERY.search(source)
        if shorthand:
            open_index = source.find("{", shorthand.start())
            close_index = matching_brace(source, open_index) if open_index != -1 else -1
            if close_index != -1:
                for field in top_level_fields(source[open_index + 1 : close_index]):
                    add_graphql_edge(result, ctx, "Query", field, edge_kind)


def top_level_fields(selection: str) -> list[str]:
    fields: list[str] = []
    i = 0
    n = len(selection)
    while i < n:
        while i < n and selection[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break
        if selection.startswith("...", i):
            i += 3
            while i < n and selection[i] in " \t":
                i += 1
            if selection.startswith("on ", i):
                i += 3
                while i < n and (selection[i].isalnum() or selection[i] == "_"):
                    i += 1
            while i < n and selection[i] in " \t\r\n":
                i += 1
            if i < n and selection[i] == "{":
                close_index = matching_brace(selection, i)
                i = n if close_index == -1 else close_index + 1
                continue
            while i < n and (selection[i].isalnum() or selection[i] == "_"):
                i += 1
            continue
        if not (selection[i].isalpha() or selection[i] == "_"):
            i += 1
            continue
        start = i
        while i < n and (selection[i].isalnum() or selection[i] == "_"):
            i += 1
        name = selection[start:i]
        while i < n and selection[i] in " \t\r\n":
            i += 1
        if i < n and selection[i] == ":":
            i += 1
            while i < n and selection[i] in " \t\r\n":
                i += 1
            alias_start = i
            while i < n and (selection[i].isalnum() or selection[i] == "_"):
                i += 1
            if alias_start != i:
                name = selection[alias_start:i]
        if name and name not in {"on"}:
            fields.append(name)
        while i < n and selection[i] in " \t\r\n":
            i += 1
        if i < n and selection[i] == "(":
            depth = 1
            i += 1
            while i < n and depth:
                if selection[i] == "(":
                    depth += 1
                elif selection[i] == ")":
                    depth -= 1
                i += 1
        while i < n and selection[i] == "@":
            i += 1
            while i < n and (selection[i].isalnum() or selection[i] == "_"):
                i += 1
            while i < n and selection[i] in " \t":
                i += 1
            if i < n and selection[i] == "(":
                depth = 1
                i += 1
                while i < n and depth:
                    if selection[i] == "(":
                        depth += 1
                    elif selection[i] == ")":
                        depth -= 1
                    i += 1
        while i < n and selection[i] in " \t\r\n":
            i += 1
        if i < n and selection[i] == "{":
            close_index = matching_brace(selection, i)
            i = n if close_index == -1 else close_index + 1
    return fields


# Keep imported helper available for tests that inspect schema blocks.
__all__ = [
    "SCHEMA_SUFFIXES",
    "extract_graphql_operations",
    "extract_graphql_schema",
    "top_level_fields",
]
