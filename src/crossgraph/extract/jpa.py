"""JPA / ORM table mapping extraction."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.xmlsafe import XML_PARSE_ERRORS, parse_xml
from crossgraph.ids import db_table_id, file_id, normalize_table_name
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

JAVA_TABLE = re.compile(
    r"""@Table\s*\(\s*(?P<args>[^)]*)\)""",
)
JAVA_ENTITY = re.compile(r"@Entity\b")
SECONDARY_TABLE = re.compile(
    r"""@SecondaryTable\s*\(\s*(?P<args>[^)]*)\)""",
)
JOIN_TABLE = re.compile(
    r"""@JoinTable\s*\(\s*(?P<args>[^)]*)\)""",
)
TABLE_NAME = re.compile(r"""(?:name|value)\s*=\s*[\"']([^\"']+)[\"']""")
TABLE_SCHEMA = re.compile(r"""schema\s*=\s*[\"']([^\"']+)[\"']""")
POSITIONAL_TABLE = re.compile(r"""^\s*[\"']([^\"']+)[\"']""")
MAPPED_ENTITY = re.compile(
    r"""@MappedEntity\s*(?:\(\s*(?:value\s*=\s*)?[\"'](?P<table>[^\"']+)[\"']\s*\))?"""
)
PANACHE_ENTITY = re.compile(
    r"\b(?:class|record)\s+([A-Za-z_][\w]*)\s+extends\s+PanacheEntity(?:Base)?\b"
)
PY_TABLENAME = re.compile(r"""__tablename__\s*=\s*[\"'](?P<table>[^\"']+)[\"']""")
SQLALCHEMY_TABLE = re.compile(r"""Table\(\s*[\"'](?P<table>[^\"']+)[\"']""")
CLASS_NAME = re.compile(r"\b(?:class|record|interface)\s+([A-Za-z_][\w]*)")
REPOSITORY = re.compile(
    r"""(?:JpaRepository|CrudRepository|PagingAndSortingRepository|ListCrudRepository|"""
    r"""ListPagingAndSortingRepository|ReactiveCrudRepository|PanacheRepository(?:Base)?)\s*<\s*([A-Za-z_][\w.]*)"""
)
JPQL_ENTITY = re.compile(r"""\b(?:from|join|update|into)\s+([A-Za-z_][\w]*)""", re.IGNORECASE)
QUERY_ANN = re.compile(
    r"""@Query\s*\(\s*(?:(?:value|query)\s*=\s*)?(?:\"\"\"(?P<block>[\s\S]*?)\"\"\"|[\"'](?P<sql>[^\"']+)[\"'])""",
)


def extract_orm_tables(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    owner = file_id(ctx.repo, ctx.relative_path)
    tables: list[tuple[str, int]] = []
    entity_map = load_entity_tables(ctx.repo_root) if ctx.language in {"java", "kotlin"} else {}
    persistence_classes = (
        load_persistence_classes(ctx.repo_root) if ctx.language in {"java", "kotlin"} else set()
    )

    if ctx.path.name == "persistence.xml":
        for table, line in _persistence_xml_tables(ctx):
            _emit_table(result, owner, table, line, reads=False, writes=False)
        return result

    class_match = CLASS_NAME.search(source)
    class_name = class_match.group(1) if class_match else ""
    listed = class_name in persistence_classes
    if ctx.language in {"java", "kotlin"} and (JAVA_ENTITY.search(source) or listed):
        tables.extend(_jpa_tables(source))
    if ctx.language in {"java", "kotlin"}:
        tables.extend(_spring_data_jdbc_tables(source))
        for match in MAPPED_ENTITY.finditer(source):
            table = match.group("table")
            if not table:
                class_match = CLASS_NAME.search(source[match.end() :])
                table = camel_to_snake(class_match.group(1)) if class_match else ""
            if table:
                tables.append((table, source[: match.start()].count("\n") + 1))
        for match in PANACHE_ENTITY.finditer(source):
            tables.append((camel_to_snake(match.group(1)), source[: match.start()].count("\n") + 1))
        for match in REPOSITORY.finditer(source):
            entity = match.group(1).split(".")[-1]
            table = entity_map.get(entity) or camel_to_snake(entity)
            line = source[: match.start()].count("\n") + 1
            _emit_table(result, owner, table, line, reads=True, writes=True)
        for match in QUERY_ANN.finditer(source):
            sql = match.group("block") or match.group("sql") or ""
            if "nativeQuery" in source[match.start() : match.end() + 40] or _looks_like_sql(sql):
                continue
            line = source[: match.start()].count("\n") + 1
            for entity in JPQL_ENTITY.findall(sql):
                table = entity_map.get(entity)
                if table:
                    _emit_table(result, owner, table, line, reads=True, writes=False)
    if ctx.language == "python":
        for match in PY_TABLENAME.finditer(source):
            tables.append((match.group("table"), source[: match.start()].count("\n") + 1))
        for match in SQLALCHEMY_TABLE.finditer(source):
            tables.append((match.group("table"), source[: match.start()].count("\n") + 1))
    for table, line in tables:
        _emit_table(result, owner, table, line, reads=False, writes=False)
    return result


@lru_cache(maxsize=32)
def load_persistence_classes(repo_root: Path) -> set[str]:
    names: set[str] = set()
    if not repo_root.exists():
        return names
    for path in repo_root.rglob("persistence.xml"):
        if not path.is_file():
            continue
        try:
            root = parse_xml(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, *XML_PARSE_ERRORS):
            continue
        for element in root.iter():
            if element.tag.rsplit("}", 1)[-1] != "class":
                continue
            text = (element.text or "").strip()
            if text:
                names.add(text.rsplit(".", 1)[-1])
    return names


def _persistence_xml_tables(ctx: FileContext) -> list[tuple[str, int]]:
    tables: list[tuple[str, int]] = []
    entity_map = load_entity_tables(ctx.repo_root)
    try:
        root = parse_xml(ctx.source)
    except XML_PARSE_ERRORS:
        return tables
    line = 1
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "class":
            continue
        text = (element.text or "").strip()
        if not text:
            continue
        simple = text.rsplit(".", 1)[-1]
        table = entity_map.get(simple) or camel_to_snake(simple)
        tables.append((table, line))
        line += 1
    return tables


def camel_to_snake(name: str) -> str:
    stepped = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", stepped).lower()


@lru_cache(maxsize=32)
def load_entity_tables(repo_root: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if not repo_root.exists():
        return mapping
    for path in repo_root.rglob("*"):
        if path.suffix.lower() not in {".java", ".kt"} or not path.is_file():
            continue
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        class_match = CLASS_NAME.search(source)
        if not class_match:
            continue
        listed = class_match.group(1) in load_persistence_classes(repo_root)
        if JAVA_ENTITY.search(source) or PANACHE_ENTITY.search(source) or listed:
            tables = (
                _jpa_tables(source)
                if JAVA_ENTITY.search(source) or listed
                else [
                    (camel_to_snake(match.group(1)), 1) for match in PANACHE_ENTITY.finditer(source)
                ]
            )
        else:
            tables = _spring_data_jdbc_tables(source)
        if tables:
            mapping[class_match.group(1)] = tables[0][0]
    return mapping


def _jpa_tables(source: str) -> list[tuple[str, int]]:
    tables: list[tuple[str, int]] = []
    class_match = CLASS_NAME.search(source)
    default = camel_to_snake(class_match.group(1)) if class_match else ""
    table_match = JAVA_TABLE.search(source)
    if table_match:
        tables.append(
            (
                _table_from_args(table_match.group("args"), default),
                source[: table_match.start()].count("\n") + 1,
            )
        )
    elif default:
        tables.append(
            (default, source[: class_match.start()].count("\n") + 1 if class_match else 1)
        )
    for match in SECONDARY_TABLE.finditer(source):
        name = _table_from_args(match.group("args"), "")
        if name:
            tables.append((name, source[: match.start()].count("\n") + 1))
    for match in JOIN_TABLE.finditer(source):
        name = _table_from_args(match.group("args"), "")
        if name:
            tables.append((name, source[: match.start()].count("\n") + 1))
    return [(table, line) for table, line in tables if table]


def _spring_data_jdbc_tables(source: str) -> list[tuple[str, int]]:
    if JAVA_ENTITY.search(source):
        return []
    if "@Table" not in source:
        return []
    if (
        "springframework.data" not in source
        and "org.springframework.data.relational" not in source
        and "@Id" not in source
    ):
        return []
    tables: list[tuple[str, int]] = []
    class_match = CLASS_NAME.search(source)
    default = camel_to_snake(class_match.group(1)) if class_match else ""
    for match in JAVA_TABLE.finditer(source):
        tables.append(
            (
                _table_from_args(match.group("args"), default),
                source[: match.start()].count("\n") + 1,
            )
        )
    return [(table, line) for table, line in tables if table]


def _table_from_args(args: str, default: str) -> str:
    name_match = TABLE_NAME.search(args)
    positional = POSITIONAL_TABLE.search(args)
    name = name_match.group(1) if name_match else positional.group(1) if positional else default
    schema_match = TABLE_SCHEMA.search(args)
    if schema_match and name:
        return f"{schema_match.group(1)}.{name}"
    return name


def _looks_like_sql(sql: str) -> bool:
    return bool(re.search(r"\b(SELECT|INSERT|UPDATE|DELETE)\b.+\bFROM\b", sql, re.IGNORECASE))


def _emit_table(
    result: Extraction,
    owner: str,
    table: str,
    line: int,
    *,
    reads: bool,
    writes: bool,
) -> None:
    normalized = normalize_table_name(table)
    node = Node(
        id=db_table_id(normalized),
        kind=NodeKind.DB_TABLE,
        name=normalized.split(".")[-1],
        qualified_name=normalized,
        extra={"orm": True, "line": line},
    )
    result.nodes.append(node)
    result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra={"line": line}))
    if reads:
        result.edges.append(
            Edge(src=owner, dst=node.id, kind=EdgeKind.SQL_READS, extra={"line": line})
        )
    if writes:
        result.edges.append(
            Edge(src=owner, dst=node.id, kind=EdgeKind.SQL_WRITES, extra={"line": line})
        )
