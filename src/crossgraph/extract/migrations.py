"""Schema extractors for Flyway, Liquibase, Prisma, TypeORM, and Drizzle."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

import yaml

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.sql import extract_sql_snippets
from crossgraph.extract.xmlsafe import XML_PARSE_ERRORS, parse_xml
from crossgraph.ids import db_table_id, file_id, normalize_table_name
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

FLYWAY_FILE = re.compile(r"^(?:[VU].+__.+|R__.+)\.sql$", re.IGNORECASE)
PRISMA_MODEL = re.compile(
    r"model\s+(?P<name>[A-Za-z_][\w]*)\s*\{(?P<body>.*?)^\}",
    re.DOTALL | re.MULTILINE,
)
PRISMA_MAP = re.compile(r"""@@map\(\s*[\"'](?P<table>[^\"']+)[\"']\s*\)""")
PRISMA_RELATION_FIELD = re.compile(
    r"^\s*(?P<field>[A-Za-z_][\w]*)\s+(?P<type>[A-Za-z_][\w]*)\??(?:\[\])?\s+.*@relation\b",
    re.MULTILINE,
)
PRISMA_MODEL_FIELD = re.compile(
    r"^\s*(?P<field>[A-Za-z_][\w]*)\s+(?P<type>[A-Za-z_][\w]*)\??(?:\[\])?",
    re.MULTILINE,
)
TYPEORM_ENTITY = re.compile(
    r"""@Entity\(\s*(?:[\"'](?P<table>[^\"']+)[\"']|\{[^}]*name\s*:\s*[\"'](?P<named>[^\"']+)[\"'])""",
)
DRIZZLE_TABLE = re.compile(
    r"""(?:pgTable|mysqlTable|sqliteTable)\(\s*[\"'](?P<table>[^\"']+)[\"']""",
)
DRIZZLE_REFERENCES = re.compile(
    r"""references\(\s*\(\)\s*=>\s*(?P<target>[A-Za-z_][\w]*)""",
)
LIQUIBASE_SQL_HINT = re.compile(r"--\s*liquibase\s+formatted\s+sql", re.IGNORECASE)
XML_SQL_TAGS = {"sql", "createTable", "addColumn", "dropTable"}


def extract_migrations(ctx: FileContext) -> Extraction:
    result = Extraction()
    name = ctx.path.name
    suffix = ctx.path.suffix.lower()
    if suffix == ".sql" and (_is_flyway_file(name) or _is_liquibase_sql(ctx)):
        result.extend(_extract_sql_schema(ctx, "flyway" if _is_flyway_file(name) else "liquibase"))
    if suffix == ".xml" and _looks_like_liquibase_xml(ctx.source):
        result.extend(_extract_liquibase_xml(ctx))
    if suffix in {".yml", ".yaml"} and _looks_like_liquibase_yaml(ctx.source):
        result.extend(_extract_liquibase_yaml(ctx))
    if name == "schema.prisma" or suffix == ".prisma":
        result.extend(_extract_prisma(ctx))
    if ctx.language in {"javascript", "typescript", "tsx"}:
        result.extend(_extract_typeorm(ctx))
        result.extend(_extract_drizzle(ctx))
    return result


def is_migration_file(path_name: str, relative_path: str = "") -> bool:
    name = path_name.lower()
    relative = relative_path.lower()
    if name == "schema.prisma" or name.endswith(".prisma"):
        return True
    if FLYWAY_FILE.match(path_name):
        return True
    if "liquibase" in name or "changelog" in name:
        return True
    return "/db/changelog" in relative or "/liquibase/" in relative


def _is_flyway_file(name: str) -> bool:
    return bool(FLYWAY_FILE.match(name))


def _is_liquibase_sql(ctx: FileContext) -> bool:
    if LIQUIBASE_SQL_HINT.search(ctx.source[:400]):
        return True
    relative = ctx.relative_path.lower()
    return "changelog" in ctx.path.name.lower() or "/liquibase/" in relative


def _looks_like_liquibase_xml(source: str) -> bool:
    head = source[:800].lower()
    return "databasechangelog" in head or "liquibase.org/xml/ns/dbchangelog" in head


def _looks_like_liquibase_yaml(source: str) -> bool:
    head = source[:400].lower()
    return "databasechangelog:" in head or "databasechangelog :" in head


def _extract_sql_schema(ctx: FileContext, tool: str) -> Extraction:
    extraction = extract_sql_snippets(ctx, [(ctx.source, 1)])
    for node in extraction.nodes:
        if node.kind == NodeKind.DB_TABLE:
            node.extra["schema_tool"] = tool
    for edge in extraction.edges:
        if edge.kind in {EdgeKind.SQL_DEFINES, EdgeKind.SQL_WRITES, EdgeKind.SQL_REFERENCES}:
            edge.extra["schema_tool"] = tool
    return extraction


def _extract_liquibase_xml(ctx: FileContext) -> Extraction:
    result = Extraction()
    try:
        root = parse_xml(ctx.source)
    except XML_PARSE_ERRORS:
        return result
    if _local_tag(root.tag) != "databaseChangeLog":
        return result
    for element in root.iter():
        tag = _local_tag(element.tag)
        line = _xml_line(ctx.source, element)
        if tag == "createTable":
            _define_table(result, ctx, element.attrib.get("tableName"), line, "liquibase", "CREATE TABLE")
        elif tag == "addColumn":
            _define_table(result, ctx, element.attrib.get("tableName"), line, "liquibase", "ALTER TABLE")
        elif tag == "dropTable":
            _define_table(result, ctx, element.attrib.get("tableName"), line, "liquibase", "DROP TABLE")
        elif tag == "addForeignKeyConstraint":
            _reference_tables(
                result,
                ctx,
                element.attrib.get("baseTableName"),
                element.attrib.get("referencedTableName"),
                line,
                "liquibase",
            )
        elif tag == "sql":
            sql = (element.text or "").strip()
            if sql:
                nested = extract_sql_snippets(ctx, [(sql, line)])
                _tag_schema(nested, "liquibase")
                result.extend(nested)
        elif tag in XML_SQL_TAGS:
            continue
    return result


def _extract_liquibase_yaml(ctx: FileContext) -> Extraction:
    result = Extraction()
    try:
        data = yaml.safe_load(ctx.source)
    except yaml.YAMLError:
        return result
    if not isinstance(data, dict):
        return result
    changelog = data.get("databaseChangeLog")
    if not isinstance(changelog, list):
        return result
    for item in changelog:
        changeset = item.get("changeSet") if isinstance(item, dict) else None
        if not isinstance(changeset, dict):
            continue
        changes = changeset.get("changes") or []
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            _apply_liquibase_yaml_change(result, ctx, change)
    return result


def _apply_liquibase_yaml_change(result: Extraction, ctx: FileContext, change: dict[str, Any]) -> None:
    if "createTable" in change and isinstance(change["createTable"], dict):
        table = change["createTable"].get("tableName")
        line = _key_line(ctx.source, str(table or "createTable"))
        _define_table(result, ctx, table, line, "liquibase", "CREATE TABLE")
        _yaml_inline_fks(result, ctx, change["createTable"], table, line)
    if "addColumn" in change and isinstance(change["addColumn"], dict):
        table = change["addColumn"].get("tableName")
        line = _key_line(ctx.source, str(table or "addColumn"))
        _define_table(result, ctx, table, line, "liquibase", "ALTER TABLE")
    if "dropTable" in change and isinstance(change["dropTable"], dict):
        table = change["dropTable"].get("tableName")
        line = _key_line(ctx.source, str(table or "dropTable"))
        _define_table(result, ctx, table, line, "liquibase", "DROP TABLE")
    if "addForeignKeyConstraint" in change and isinstance(change["addForeignKeyConstraint"], dict):
        spec = change["addForeignKeyConstraint"]
        line = _key_line(ctx.source, str(spec.get("baseTableName") or "addForeignKeyConstraint"))
        _reference_tables(
            result,
            ctx,
            spec.get("baseTableName"),
            spec.get("referencedTableName"),
            line,
            "liquibase",
        )
    if "sql" in change:
        sql_value = change["sql"]
        sql = sql_value.get("sql") if isinstance(sql_value, dict) else sql_value
        if isinstance(sql, str) and sql.strip():
            line = _key_line(ctx.source, "sql")
            nested = extract_sql_snippets(ctx, [(sql, line)])
            _tag_schema(nested, "liquibase")
            result.extend(nested)


def _yaml_inline_fks(
    result: Extraction,
    ctx: FileContext,
    create_table: dict[str, Any],
    table: Any,
    line: int,
) -> None:
    columns = create_table.get("columns") or []
    if not isinstance(columns, list):
        return
    for column in columns:
        spec = column.get("column") if isinstance(column, dict) else None
        if not isinstance(spec, dict):
            continue
        constraints = spec.get("constraints") or {}
        referenced = None
        if isinstance(constraints, dict):
            referenced = constraints.get("referencedTableName")
        if referenced:
            _reference_tables(result, ctx, table, referenced, line, "liquibase")


def _extract_prisma(ctx: FileContext) -> Extraction:
    result = Extraction()
    models: dict[str, str] = {}
    bodies: dict[str, tuple[str, int]] = {}
    for match in PRISMA_MODEL.finditer(ctx.source):
        name = match.group("name")
        body = match.group("body")
        mapped = PRISMA_MAP.search(body)
        table = mapped.group("table") if mapped else name
        models[name] = table
        bodies[name] = (body, ctx.source[: match.start()].count("\n") + 1)
    for name, table in models.items():
        body, line = bodies[name]
        _define_table(result, ctx, table, line, "prisma", "MODEL")
        related: set[str] = set()
        for field in PRISMA_RELATION_FIELD.finditer(body):
            related.add(field.group("type"))
        for field in PRISMA_MODEL_FIELD.finditer(body):
            target = field.group("type")
            if target in models and target != name:
                related.add(target)
        owner = models[name]
        for target_model in related:
            target_table = models.get(target_model)
            if target_table and target_table != owner:
                line = bodies[name][1]
                _reference_tables(result, ctx, owner, target_table, line, "prisma")
    return result


def _extract_typeorm(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if "@Entity" not in source and "typeorm" not in source.lower():
        return result
    tables: list[tuple[str, int]] = []
    for match in TYPEORM_ENTITY.finditer(source):
        table = match.group("table") or match.group("named")
        if table:
            tables.append((table, source[: match.start()].count("\n") + 1))
    if not tables and "@Entity()" in source.replace(" ", ""):
        class_match = re.search(r"\bclass\s+([A-Za-z_][\w]*)", source)
        if class_match:
            tables.append((class_match.group(1), source[: class_match.start()].count("\n") + 1))
    for table, line in tables:
        _define_table(result, ctx, table, line, "typeorm", "ENTITY")
    return result


def _extract_drizzle(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if not any(token in source for token in ("pgTable", "mysqlTable", "sqliteTable")):
        return result
    declared: dict[str, str] = {}
    for match in DRIZZLE_TABLE.finditer(source):
        table = match.group("table")
        line = source[: match.start()].count("\n") + 1
        _define_table(result, ctx, table, line, "drizzle", "TABLE")
        assign = re.search(
            rf"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_][\w]*)\s*=\s*(?:pgTable|mysqlTable|sqliteTable)\(\s*[\"']{re.escape(table)}[\"']",
            source,
        )
        if assign:
            declared[assign.group(1)] = table
    for match in DRIZZLE_REFERENCES.finditer(source):
        target_var = match.group("target")
        target_table = declared.get(target_var) or target_var
        owner = _enclosing_drizzle_table(source, match.start(), declared)
        if owner and target_table:
            line = source[: match.start()].count("\n") + 1
            _reference_tables(result, ctx, owner, target_table, line, "drizzle")
    return result


def _enclosing_drizzle_table(source: str, index: int, declared: dict[str, str]) -> str | None:
    prefix = source[:index]
    last_table = None
    last_pos = -1
    for match in DRIZZLE_TABLE.finditer(prefix):
        if match.start() >= last_pos:
            last_pos = match.start()
            last_table = match.group("table")
    if last_table:
        return last_table
    return next(iter(declared.values()), None)


def _define_table(
    result: Extraction,
    ctx: FileContext,
    table: Any,
    line: int,
    tool: str,
    statement: str,
) -> Node | None:
    if not isinstance(table, str) or not table.strip():
        return None
    node = _table_node(table, ctx, line, tool)
    result.nodes.append(node)
    owner = file_id(ctx.repo, ctx.relative_path)
    extra = {"statement": statement, "line": line, "schema_tool": tool}
    result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.SQL_DEFINES, extra=extra))
    result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra=extra))
    if statement != "MODEL":
        result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.SQL_WRITES, extra=extra))
    return node


def _reference_tables(
    result: Extraction,
    ctx: FileContext,
    base_table: Any,
    referenced: Any,
    line: int,
    tool: str,
) -> None:
    if not isinstance(base_table, str) or not isinstance(referenced, str):
        return
    if not base_table.strip() or not referenced.strip():
        return
    owner = _table_node(base_table, ctx, line, tool)
    target = _table_node(referenced, ctx, line, tool)
    result.nodes.extend([owner, target])
    result.edges.append(
        Edge(
            src=owner.id,
            dst=target.id,
            kind=EdgeKind.SQL_REFERENCES,
            extra={
                "line": line,
                "schema_tool": tool,
                "from_table": normalize_table_name(base_table),
                "to_table": normalize_table_name(referenced),
            },
        )
    )


def _table_node(table: str, ctx: FileContext, line: int, tool: str) -> Node:
    normalized = normalize_table_name(table)
    return Node(
        id=db_table_id(normalized),
        kind=NodeKind.DB_TABLE,
        name=normalized.split(".")[-1],
        qualified_name=normalized,
        extra={"defined_in": ctx.repo, "line": line, "schema_tool": tool},
    )


def _tag_schema(extraction: Extraction, tool: str) -> None:
    for node in extraction.nodes:
        if node.kind == NodeKind.DB_TABLE:
            node.extra["schema_tool"] = tool
    for edge in extraction.edges:
        edge.extra.setdefault("schema_tool", tool)


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _xml_line(source: str, element: ET.Element) -> int:
    table = (
        element.attrib.get("tableName")
        or element.attrib.get("baseTableName")
        or _local_tag(element.tag)
    )
    return _key_line(source, table)


def _key_line(source: str, needle: str) -> int:
    if not needle:
        return 1
    for index, line in enumerate(source.splitlines(), start=1):
        if needle in line:
            return index
    return 1
