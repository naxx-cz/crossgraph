"""JPA / ORM table mapping extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.ids import db_table_id, file_id, normalize_table_name
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

JAVA_TABLE = re.compile(r"""@Table\s*\(\s*(?:name\s*=\s*)?[\"'](?P<table>[^\"']+)[\"']""")
JAVA_ENTITY = re.compile(r"@Entity\b")
MAPPED_ENTITY = re.compile(
    r"""@MappedEntity\s*(?:\(\s*(?:value\s*=\s*)?[\"'](?P<table>[^\"']+)[\"']\s*\))?"""
)
PANACHE_ENTITY = re.compile(r"\b(?:class|record)\s+([A-Za-z_][\w]*)\s+extends\s+PanacheEntity(?:Base)?\b")
PY_TABLENAME = re.compile(r"""__tablename__\s*=\s*[\"'](?P<table>[^\"']+)[\"']""")
SQLALCHEMY_TABLE = re.compile(r"""Table\(\s*[\"'](?P<table>[^\"']+)[\"']""")


def extract_orm_tables(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    owner = file_id(ctx.repo, ctx.relative_path)
    tables: list[tuple[str, int]] = []
    if ctx.language in {"java", "kotlin"} and JAVA_ENTITY.search(source):
        match = JAVA_TABLE.search(source)
        if match:
            tables.append((match.group("table"), source[: match.start()].count("\n") + 1))
        else:
            class_match = re.search(r"\b(?:class|record)\s+([A-Za-z_][\w]*)", source)
            if class_match:
                tables.append((class_match.group(1), source[: class_match.start()].count("\n") + 1))
    if ctx.language in {"java", "kotlin"}:
        for match in MAPPED_ENTITY.finditer(source):
            table = match.group("table")
            if not table:
                class_match = re.search(r"\b(?:class|record)\s+([A-Za-z_][\w]*)", source[match.end() :])
                table = class_match.group(1) if class_match else ""
            if table:
                tables.append((table, source[: match.start()].count("\n") + 1))
        for match in PANACHE_ENTITY.finditer(source):
            tables.append((match.group(1), source[: match.start()].count("\n") + 1))
    if ctx.language == "python":
        for match in PY_TABLENAME.finditer(source):
            tables.append((match.group("table"), source[: match.start()].count("\n") + 1))
        for match in SQLALCHEMY_TABLE.finditer(source):
            tables.append((match.group("table"), source[: match.start()].count("\n") + 1))
    for table, line in tables:
        normalized = normalize_table_name(table)
        node = Node(
            id=db_table_id(normalized),
            kind=NodeKind.DB_TABLE,
            name=normalized.split(".")[-1],
            qualified_name=normalized,
            extra={"orm": True, "line": line},
        )
        result.nodes.append(node)
        result.edges.append(
            Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra={"line": line})
        )
    return result
