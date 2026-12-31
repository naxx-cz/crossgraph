from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.extract.base import FileContext
from crossgraph.extract.jpa import camel_to_snake, load_entity_tables
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures"
SPRING = FIXTURES / "spring-data"
MULTI = FIXTURES / "spring-data-multi-repo"


def _ctx(path: Path, repo_root: Path, repo: str = "spring-data") -> FileContext:
    source = path.read_text(encoding="utf-8")
    return FileContext(
        repo=repo,
        repo_root=repo_root,
        path=path,
        relative_path=path.relative_to(repo_root).as_posix(),
        language=language_for_path(path.name),
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def _tables(path: Path, repo_root: Path = SPRING) -> set[str]:
    load_entity_tables.cache_clear()
    extraction = extract_file(_ctx(path, repo_root))
    return {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}


def test_camel_to_snake_matches_spring_physical_naming() -> None:
    assert camel_to_snake("OrderItem") == "order_item"
    assert camel_to_snake("HTTPProxy") == "http_proxy"


def test_jpa_schema_secondary_join_and_repository() -> None:
    entity = SPRING / "src/main/java/com/example/catalog/OrderItem.java"
    tables = _tables(entity)
    assert "sales.order_item" in tables
    assert "order_item_details" in tables
    assert "order_item_tags" in tables

    repo = SPRING / "src/main/java/com/example/catalog/OrderItemRepository.java"
    extraction = extract_file(_ctx(repo, SPRING))
    repo_tables = {
        node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE
    }
    assert "sales.order_item" in repo_tables or "order_item" in repo_tables
    assert any(edge.kind == EdgeKind.SQL_READS for edge in extraction.edges)
    assert any(
        node.kind == NodeKind.DB_TABLE and node.qualified_name.endswith("order_item")
        for node in extraction.nodes
    )


def test_jdbc_and_spring_data_jdbc_tables() -> None:
    jdbc = _tables(SPRING / "src/main/java/com/example/catalog/OrderItemJdbc.java")
    assert "order_item_audit" in jdbc
    assert "order_item_details" in jdbc
    mapped = _tables(SPRING / "src/main/java/com/example/catalog/OrderItemRecord.java")
    assert "order_item_jdbc" in mapped


def test_scheduled_jobs_and_shedlock() -> None:
    path = SPRING / "src/main/java/com/example/catalog/CleanupJobs.java"
    extraction = extract_file(_ctx(path, SPRING))
    jobs = {node.name: node for node in extraction.nodes if node.kind == NodeKind.SCHEDULED_JOB}
    assert "cleanup" in jobs
    assert jobs["cleanup"].extra.get("cron") == "0 0 * * * *"
    assert "cleanupOrderItems" in jobs
    assert "heartbeat" in jobs
    assert any(edge.kind == EdgeKind.SCHEDULES for edge in extraction.edges)
    assert any(
        node.kind == NodeKind.DB_TABLE and node.qualified_name == "order_item_audit"
        for node in extraction.nodes
    )


def test_migration_table_change_impacts_jpa_consumer(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'spring-data.db'}"
    config = load_config(config_path=MULTI / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        tables = {node.qualified_name for node in store.list_nodes(kind=NodeKind.DB_TABLE)}
        assert "order_item" in tables
        readers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.SQL_READS)
            if store.get_node(edge.src)
            and store.get_node(edge.dst)
            and store.get_node(edge.dst).qualified_name == "order_item"
        }
        definers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.DEFINES)
            if store.get_node(edge.src)
            and store.get_node(edge.dst)
            and store.get_node(edge.dst).kind == NodeKind.DB_TABLE
            and store.get_node(edge.dst).qualified_name == "order_item"
        }
        assert "catalog-service" in readers or "catalog-service" in definers

        queries = QueryService(store)
        impact = queries.impact_of_diff(
            repo="schema-service",
            changed_files=["src/main/resources/db/migration/V1__order_items.sql"],
        )
        assert "error" not in impact
        impacted = {item["repo"] for item in impact["impacted_repos"]}
        assert "schema-service" in impacted
        assert "catalog-service" in impacted
        tables_touched = impact["touched_boundaries"].get("db_table") or []
        assert any(item["name"] == "order_item" for item in tables_touched)
    finally:
        store.close()
