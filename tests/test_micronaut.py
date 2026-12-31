from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures"
MICRONAUT = FIXTURES / "micronaut"
MULTI = FIXTURES / "micronaut-multi-repo"


def _ctx(path: Path, repo_root: Path, repo: str = "micronaut") -> FileContext:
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


def test_micronaut_http_placeholders_uris_and_client_id() -> None:
    endpoints = {
        (node.extra.get("method"), node.extra.get("path"))
        for node in extract_file(
            _ctx(
                MICRONAUT / "src/main/java/com/example/micronaut/CatalogController.java", MICRONAUT
            )
        ).nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }
    assert ("GET", "/svc/mn/items") in endpoints
    assert ("GET", "/svc/mn/items/all") in endpoints
    assert ("GET", "/svc/mn/items/{}") in endpoints
    assert ("POST", "/svc/mn/items") in endpoints

    clients = {
        (node.extra.get("method"), node.extra.get("path"))
        for node in extract_file(
            _ctx(MICRONAUT / "src/main/java/com/example/micronaut/CatalogClient.java", MICRONAUT)
        ).nodes
        if node.kind == NodeKind.HTTP_CLIENT_CALL
    }
    assert ("GET", "/api/items/{}") in clients


def test_micronaut_messaging_placeholders_and_scheduling() -> None:
    messaging = extract_file(
        _ctx(MICRONAUT / "src/main/java/com/example/micronaut/CatalogMessaging.java", MICRONAUT)
    )
    topics = {node.name for node in messaging.nodes if node.kind == NodeKind.KAFKA_TOPIC}
    assert "mn-orders" in topics
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in messaging.edges)
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in messaging.edges)
    assert any(
        node.kind == NodeKind.RABBITMQ_QUEUE and node.name == "mn-notify"
        for node in messaging.nodes
    )
    assert any(
        node.kind == NodeKind.RABBITMQ_EXCHANGE and node.name == "mn-exchange"
        for node in messaging.nodes
    )

    jobs = extract_file(
        _ctx(MICRONAUT / "src/main/java/com/example/micronaut/CatalogJobs.java", MICRONAUT)
    )
    scheduled = [node for node in jobs.nodes if node.kind == NodeKind.SCHEDULED_JOB]
    assert scheduled
    assert scheduled[0].extra.get("cron") == "0 0 * * * *"
    assert scheduled[0].extra.get("framework") == "micronaut-scheduling"


def test_micronaut_client_links_to_spring_and_kafka(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'micronaut.db'}"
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
