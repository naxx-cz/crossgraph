from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.extract.base import FileContext
from crossgraph.extract.jpa import load_entity_tables
from crossgraph.extract.jvm.jaxrs import load_application_path
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures"
QUARKUS = FIXTURES / "quarkus"
MULTI = FIXTURES / "quarkus-multi-repo"


def _ctx(path: Path, repo_root: Path, repo: str = "quarkus") -> FileContext:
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


def test_quarkus_rest_routes_client_and_prefixes() -> None:
    load_application_path.cache_clear()
    endpoints = {
        (node.extra.get("method"), node.extra.get("path"))
        for node in extract_file(
            _ctx(QUARKUS / "src/main/java/com/example/quarkus/ItemResource.java", QUARKUS)
        ).nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }
    assert ("GET", "/svc/api/rest/qx/items") in endpoints
    assert ("GET", "/svc/api/rest/qx/items/{}") in endpoints
    assert ("POST", "/svc/api/rest/qx/items") in endpoints

    routes = {
        (node.extra.get("method"), node.extra.get("path"))
        for node in extract_file(
            _ctx(QUARKUS / "src/main/java/com/example/quarkus/ItemRoutes.java", QUARKUS)
        ).nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }
    assert ("GET", "/svc/api/rest/rx/health") in routes

    clients = {
        (node.extra.get("method"), node.extra.get("path"))
        for node in extract_file(
            _ctx(QUARKUS / "src/main/java/com/example/quarkus/CatalogClient.java", QUARKUS)
        ).nodes
        if node.kind == NodeKind.HTTP_CLIENT_CALL
    }
    assert ("GET", "/api/items/{}") in clients


def test_quarkus_messaging_panache_and_scheduling() -> None:
    load_entity_tables.cache_clear()
    messaging = extract_file(
        _ctx(QUARKUS / "src/main/java/com/example/quarkus/ItemMessaging.java", QUARKUS)
    )
    topics = {node.name for node in messaging.nodes if node.kind == NodeKind.KAFKA_TOPIC}
    assert "orders.created" in topics
    assert "items.created" in topics
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in messaging.edges)
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in messaging.edges)

    repo = extract_file(
        _ctx(QUARKUS / "src/main/java/com/example/quarkus/ItemRepository.java", QUARKUS)
    )
    tables = {node.qualified_name for node in repo.nodes if node.kind == NodeKind.DB_TABLE}
    assert "qx_items" in tables
    assert any(edge.kind == EdgeKind.SQL_READS for edge in repo.edges)

    jobs = extract_file(_ctx(QUARKUS / "src/main/java/com/example/quarkus/ItemJobs.java", QUARKUS))
    scheduled = {node.name: node for node in jobs.nodes if node.kind == NodeKind.SCHEDULED_JOB}
    assert scheduled["tick"].extra.get("every") == "10s"
    assert scheduled["cron"].extra.get("cron") == "0 0 * * * *"
    assert scheduled["tick"].extra.get("framework") == "quarkus-scheduler"


def test_quarkus_client_links_to_spring_and_kafka(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'quarkus.db'}"
    config = load_config(config_path=MULTI / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        http_links = []
        for edge in store.list_edges(kind=EdgeKind.HTTP_CALLS):
            src = store.get_node(edge.src)
            dst = store.get_node(edge.dst)
            if src and dst:
                http_links.append((src.repo, dst.repo, dst.extra.get("path")))
        assert ("order-service", "catalog-service", "/api/items/{}") in http_links

        kafka_producers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.KAFKA_PRODUCES)
            if store.get_node(edge.src)
            and store.get_node(edge.dst)
            and store.get_node(edge.dst).name == "orders.created"
        }
        kafka_consumers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.KAFKA_CONSUMES)
            if store.get_node(edge.src)
            and store.get_node(edge.dst)
            and store.get_node(edge.dst).name == "orders.created"
        }
        assert "catalog-service" in kafka_producers
        assert "order-service" in kafka_consumers

        queries = QueryService(store)
        http_impact = queries.impact_of_diff(
            repo="catalog-service",
            changed_files=["src/main/java/com/example/catalog/CatalogController.java"],
        )
        assert "error" not in http_impact
        assert "order-service" in {item["repo"] for item in http_impact["impacted_repos"]}

        kafka_impact = queries.impact_of_diff(
            repo="catalog-service",
            changed_files=["src/main/java/com/example/catalog/CatalogEvents.java"],
        )
        assert "error" not in kafka_impact
        assert "order-service" in {item["repo"] for item in kafka_impact["impacted_repos"]}
    finally:
        store.close()
