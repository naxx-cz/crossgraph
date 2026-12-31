"""SQL extraction from .sql files and embedded SQL strings via sqlglot."""

from __future__ import annotations

import re
from typing import Any

import sqlglot
from sqlglot import exp

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.ids import db_table_id, file_id, normalize_table_name
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

SQL_FILE_SUFFIXES = {".sql"}
EMBEDDED_SQL_HINT = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE|JOIN|MERGE)\b",
    re.IGNORECASE,
)
STRING_LITERAL = re.compile(
    r"""(?P<quote>'''|\"\"\"|'|\")(?P<body>(?:\\.|(?!\1).)*?)(?P=quote)""",
    re.DOTALL,
)
READ_EXPRESSIONS = (exp.Select, exp.Union, exp.Except, exp.Intersect)
WRITE_EXPRESSIONS = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create)


def extract_sql(ctx: FileContext) -> Extraction:
    suffix = ctx.path.suffix.lower()
    snippets: list[tuple[str, int]] = []
    if suffix in SQL_FILE_SUFFIXES:
        snippets.append((ctx.source, 1))
    else:
        snippets.extend(_embedded_sql_snippets(ctx.source))
    return extract_sql_snippets(ctx, snippets)


def extract_sql_snippets(ctx: FileContext, snippets: list[tuple[str, int]]) -> Extraction:
    result = Extraction()
    owner = file_id(ctx.repo, ctx.relative_path)
    for sql, line in snippets:
        _extract_sql_text(result, ctx, sql, owner, line)
    return result


def _embedded_sql_snippets(source: str) -> list[tuple[str, int]]:
    snippets: list[tuple[str, int]] = []
    for match in STRING_LITERAL.finditer(source):
        body = match.group("body")
        if not body or not EMBEDDED_SQL_HINT.search(body):
            continue
        line = source[: match.start()].count("\n") + 1
        snippets.append((body, line))
    # Native @Query / text( / jdbc snippets that used concatenation still often
    # appear as a single string; the regex above covers the common cases.
    return snippets


def _extract_sql_text(
    result: Extraction,
    ctx: FileContext,
    sql: str,
    owner_id: str,
    line: int,
) -> None:
    statements = _parse_sql(sql)
    for statement in statements:
        if statement is None:
            continue
        if isinstance(statement, exp.Create) and str(statement.args.get("kind", "")).upper() == "TABLE":
            table = _table_name(statement.this)
            if table:
                node = _table_node(table, ctx, line)
                result.nodes.append(node)
                result.edges.append(
                    Edge(
                        src=owner_id,
                        dst=node.id,
                        kind=EdgeKind.SQL_WRITES,
                        extra={"statement": "CREATE TABLE", "line": line},
                    )
                )
                result.edges.append(
                    Edge(
                        src=owner_id,
                        dst=node.id,
                        kind=EdgeKind.SQL_DEFINES,
                        extra={"statement": "CREATE TABLE", "line": line},
                    )
                )
                _emit_fk_references(result, ctx, statement, table, line)
            continue
        if isinstance(statement, exp.Alter):
            table = _table_name(statement.this)
            if table:
                node = _table_node(table, ctx, line)
                result.nodes.append(node)
                result.edges.append(
                    Edge(
                        src=owner_id,
                        dst=node.id,
                        kind=EdgeKind.SQL_WRITES,
                        extra={"statement": "ALTER TABLE", "line": line},
                    )
                )
                result.edges.append(
                    Edge(
                        src=owner_id,
                        dst=node.id,
                        kind=EdgeKind.SQL_DEFINES,
                        extra={"statement": "ALTER TABLE", "line": line},
                    )
                )
                _emit_fk_references(result, ctx, statement, table, line)
            continue
        if isinstance(statement, exp.Drop) and str(statement.args.get("kind", "")).upper() == "TABLE":
            table = _drop_table_name(statement)
            if table:
                node = _table_node(table, ctx, line)
                result.nodes.append(node)
                result.edges.append(
                    Edge(
                        src=owner_id,
                        dst=node.id,
                        kind=EdgeKind.SQL_WRITES,
                        extra={"statement": "DROP TABLE", "line": line},
                    )
                )
                result.edges.append(
                    Edge(
                        src=owner_id,
                        dst=node.id,
                        kind=EdgeKind.SQL_DEFINES,
                        extra={"statement": "DROP TABLE", "line": line},
                    )
                )
            continue
        reads, writes = _tables_for_statement(statement)
        for table in reads:
            node = _table_node(table, ctx, line)
            result.nodes.append(node)
            result.edges.append(
                Edge(
                    src=owner_id,
                    dst=node.id,
                    kind=EdgeKind.SQL_READS,
                    extra={"line": line},
                )
            )
        for table in writes:
            node = _table_node(table, ctx, line)
            result.nodes.append(node)
            result.edges.append(
                Edge(
                    src=owner_id,
                    dst=node.id,
                    kind=EdgeKind.SQL_WRITES,
                    extra={"line": line},
                )
            )


def _parse_sql(sql: str) -> list[Any]:
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        return []
    fallback: list[Any] = []
    for dialect in (None, "postgres", "mysql", "sqlite", "tsql"):
        try:
            parsed = sqlglot.parse(cleaned, read=dialect)
        except Exception:  # noqa: S112 - sqlglot dialect parsers raise heterogeneous errors
            continue
        statements = [item for item in parsed if item is not None]
        if not statements:
            continue
        # sqlglot returns Command instead of raising when a dialect cannot parse
        # the statement. Default/Postgres parsing does that for MySQL backticks,
        # which would skip CREATE TABLE in newly added migrations.
        if all(isinstance(item, exp.Command) for item in statements):
            if not fallback:
                fallback = statements
            continue
        return statements
    return fallback


def _tables_for_statement(statement: Any) -> tuple[set[str], set[str]]:
    reads: set[str] = set()
    writes: set[str] = set()
    if isinstance(statement, WRITE_EXPRESSIONS):
        target = _table_name(statement.this)
        if target:
            writes.add(target)
        for table in statement.find_all(exp.Table):
            name = _table_name(table)
            if name and name != target:
                reads.add(name)
        return reads, writes
    if isinstance(statement, READ_EXPRESSIONS) or statement.find(exp.Select):
        for table in statement.find_all(exp.Table):
            name = _table_name(table)
            if name:
                reads.add(name)
    return reads, writes


def _table_name(node: Any) -> str | None:
    if node is None:
        return None
    if isinstance(node, exp.Table):
        parts = [part for part in (node.catalog, node.db, node.name) if part]
        if not parts:
            return None
        return normalize_table_name(".".join(parts))
    if isinstance(node, exp.Schema):
        return _table_name(node.this)
    name = getattr(node, "name", None)
    if isinstance(name, str) and name:
        return normalize_table_name(name)
    return None


def _drop_table_name(statement: Any) -> str | None:
    table = _table_name(statement.this)
    if table:
        return table
    for node in statement.find_all(exp.Table):
        name = _table_name(node)
        if name:
            return name
    return None


def _emit_fk_references(
    result: Extraction,
    ctx: FileContext,
    statement: Any,
    owner_table: str,
    line: int,
) -> None:
    owner = _table_node(owner_table, ctx, line)
    result.nodes.append(owner)
    seen: set[str] = set()
    for ref in statement.find_all(exp.Reference):
        target = _reference_table(ref)
        if not target or target == owner_table or target in seen:
            continue
        seen.add(target)
        target_node = _table_node(target, ctx, line)
        result.nodes.append(target_node)
        result.edges.append(
            Edge(
                src=owner.id,
                dst=target_node.id,
                kind=EdgeKind.SQL_REFERENCES,
                extra={"line": line, "from_table": owner_table, "to_table": target},
            )
        )


def _reference_table(ref: Any) -> str | None:
    this = getattr(ref, "this", None)
    if isinstance(this, exp.Schema):
        return _table_name(this.this)
    return _table_name(this)


def _table_node(table: str, ctx: FileContext, line: int) -> Node:
    normalized = normalize_table_name(table)
    return Node(
        id=db_table_id(normalized),
        kind=NodeKind.DB_TABLE,
        name=normalized.split(".")[-1],
        qualified_name=normalized,
        extra={"defined_in": ctx.repo, "line": line},
    )
