from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.sql import extract_sql
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures"


def _ctx(path: Path, repo: str = "db") -> FileContext:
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


def test_sql_file_creates_tables_and_writes() -> None:
    extraction = extract_sql(
        _ctx(FIXTURES / "multi-repo/order-service/src/main/resources/db/migration/V1__orders.sql")
    )
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "orders" in tables
    assert "inventory" in tables
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in extraction.edges)


def test_embedded_java_sql() -> None:
    extraction = extract_sql(
        _ctx(FIXTURES / "multi-repo/order-service/src/main/java/com/example/orders/OrderRepository.java")
    )
    reads = [edge for edge in extraction.edges if edge.kind == EdgeKind.SQL_READS]
    writes = [edge for edge in extraction.edges if edge.kind == EdgeKind.SQL_WRITES]
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "orders" in tables
    assert reads
    assert writes


def test_embedded_python_sqlalchemy_text() -> None:
    extraction = extract_sql(_ctx(FIXTURES / "multi-repo/inventory-service/app/main.py"))
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "inventory" in tables
    assert "orders" in tables
    assert any(edge.kind == EdgeKind.SQL_READS for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in extraction.edges)
