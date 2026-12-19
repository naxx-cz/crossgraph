from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.migrations import extract_migrations
from crossgraph.extract.sql import extract_sql
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "infra-multi-repo"


def _ctx(path: Path, repo: str = "schema") -> FileContext:
    source = path.read_text(encoding="utf-8")
    return FileContext(
        repo=repo,
        repo_root=path.parent,
        path=path,
        relative_path=path.name,
        language=language_for_path(path.name),
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def test_flyway_sql_defines_tables_and_foreign_keys() -> None:
    path = FIXTURES / "order-service/src/main/resources/db/migration/V1__orders.sql"
    extraction = extract_sql(_ctx(path, "order-service"))
    extraction.extend(extract_migrations(_ctx(path, "order-service")))
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "orders" in tables
    assert "order_items" in tables
    assert any(edge.kind == EdgeKind.SQL_DEFINES for edge in extraction.edges)
    refs = [edge for edge in extraction.edges if edge.kind == EdgeKind.SQL_REFERENCES]
    assert refs
    assert any(edge.extra.get("to_table") == "orders" or edge.dst.endswith("orders") for edge in refs)


def test_flyway_undo_and_repeatable_migrations() -> None:
    undo = extract_migrations(
        _ctx(FIXTURES / "order-service/src/main/resources/db/migration/U1__orders.sql", "order-service")
    )
    tables = {node.qualified_name for node in undo.nodes if node.kind == NodeKind.DB_TABLE}
    assert "order_items" in tables
    repeatable = extract_migrations(
        _ctx(FIXTURES / "order-service/src/main/resources/db/migration/R__order_views.sql", "order-service")
    )
    repeat_tables = {node.qualified_name for node in repeatable.nodes if node.kind == NodeKind.DB_TABLE}
    assert "order_audit" in repeat_tables
    assert any(edge.kind == EdgeKind.SQL_REFERENCES for edge in repeatable.edges)


def test_liquibase_xml_changelog() -> None:
    extraction = extract_migrations(_ctx(FIXTURES / "inventory-service/liquibase/changelog.xml", "inventory-service"))
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "inventory" in tables
    assert "inventory_audit" in tables
    assert "inventory_locks" in tables
    assert any(edge.kind == EdgeKind.SQL_DEFINES for edge in extraction.edges)
    refs = [edge for edge in extraction.edges if edge.kind == EdgeKind.SQL_REFERENCES]
    assert any(edge.extra.get("from_table") == "inventory_audit" for edge in refs)


def test_liquibase_yaml_changelog() -> None:
    extraction = extract_migrations(_ctx(FIXTURES / "inventory-service/liquibase/changelog.yaml", "inventory-service"))
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "inventory_reservations" in tables
    assert "inventory" in tables
    assert any(edge.kind == EdgeKind.SQL_REFERENCES for edge in extraction.edges)


def test_prisma_models_maps_and_relations() -> None:
    extraction = extract_migrations(_ctx(FIXTURES / "catalog-service/schema.prisma", "catalog-service"))
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "products" in tables
    assert "categories" in tables
    refs = [edge for edge in extraction.edges if edge.kind == EdgeKind.SQL_REFERENCES]
    assert any(edge.extra.get("from_table") == "products" and edge.extra.get("to_table") == "categories" for edge in refs)


def test_typeorm_and_drizzle_tables() -> None:
    extraction = extract_migrations(_ctx(FIXTURES / "catalog-service/src/schema.ts", "catalog-service"))
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "catalog_items" in tables
    assert "catalog_products" in tables
    assert "catalog_categories" in tables
    refs = [edge for edge in extraction.edges if edge.kind == EdgeKind.SQL_REFERENCES]
    assert any(
        edge.extra.get("from_table") == "catalog_products" and edge.extra.get("to_table") == "catalog_categories"
        for edge in refs
    )
