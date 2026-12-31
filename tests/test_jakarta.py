from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.extract.base import FileContext
from crossgraph.extract.jpa import load_entity_tables, load_persistence_classes
from crossgraph.extract.jvm.jaxrs import load_application_path, load_resource_sources
from crossgraph.extract.jvm.webxml import load_webxml
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures"
JAKARTA = FIXTURES / "jakarta"
WEBXML = FIXTURES / "jakarta-webxml"
MULTI = FIXTURES / "jakarta-multi-repo"


def _clear_caches() -> None:
    load_application_path.cache_clear()
    load_resource_sources.cache_clear()
    load_webxml.cache_clear()
    load_entity_tables.cache_clear()
    load_persistence_classes.cache_clear()


def _ctx(path: Path, repo_root: Path, repo: str = "jakarta") -> FileContext:
    source = path.read_text(encoding="utf-8")
    language = language_for_path(path.name) or ("xml" if path.suffix == ".xml" else None)
    return FileContext(
        repo=repo,
        repo_root=repo_root,
        path=path,
        relative_path=path.relative_to(repo_root).as_posix(),
        language=language,
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def _pairs(path: Path, repo_root: Path, kind: NodeKind) -> set[tuple[str, str]]:
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extract_file(_ctx(path, repo_root)).nodes
        if node.kind == kind
    }


def test_jakarta_jaxrs_servlets_clients_and_webxml() -> None:
    _clear_caches()
    java = JAKARTA / "src/main/java/com/example/jakarta"
    endpoints = _pairs(java / "OrderResource.java", JAKARTA, NodeKind.HTTP_ENDPOINT)
    assert ("GET", "/rest/orders") in endpoints
    assert ("GET", "/rest/orders/{}/items") in endpoints
    assert ("GET", "/rest/orders/{}/items/{}") in endpoints
    item_endpoints = _pairs(java / "OrderItemResource.java", JAKARTA, NodeKind.HTTP_ENDPOINT)
    assert ("GET", "/rest") in item_endpoints
    assert ("GET", "/rest/{}") in item_endpoints

    legacy = _pairs(java / "LegacyResource.java", JAKARTA, NodeKind.HTTP_ENDPOINT)
    assert ("GET", "/rest/legacy") in legacy

    health = _pairs(java / "HealthServlet.java", JAKARTA, NodeKind.HTTP_ENDPOINT)
    assert ("GET", "/health") in health
    assert ("POST", "/ready") in health

    status = _pairs(java / "StatusServlet.java", JAKARTA, NodeKind.HTTP_ENDPOINT)
    assert ("GET", "/status") in status

    clients = _pairs(java / "CatalogClient.java", JAKARTA, NodeKind.HTTP_CLIENT_CALL)
    assert ("GET", "/api/items/{}") in clients

    gateway = _pairs(java / "CatalogGateway.java", JAKARTA, NodeKind.HTTP_CLIENT_CALL)
    assert ("GET", "/api/items/{}") in gateway

    webxml = _pairs(
        WEBXML / "src/main/java/com/example/webxml/InvoiceResource.java",
        WEBXML,
        NodeKind.HTTP_ENDPOINT,
    )
    assert ("GET", "/api/invoices") in webxml


def test_jakarta_jms_jpa_messaging_and_timers() -> None:
    _clear_caches()
    java = JAKARTA / "src/main/java/com/example/jakarta"
    mdb = extract_file(_ctx(java / "OrderMdb.java", JAKARTA))
    destinations = {node.name for node in mdb.nodes if node.kind == NodeKind.JMS_DESTINATION}
    assert "orders.queue" in destinations
    assert any(edge.kind == EdgeKind.JMS_CONSUMES for edge in mdb.edges)

    producer = extract_file(_ctx(java / "OrderProducer.java", JAKARTA))
    produced = {node.name for node in producer.nodes if node.kind == NodeKind.JMS_DESTINATION}
    assert "orders.queue" in produced
    assert any(edge.kind == EdgeKind.JMS_SENDS for edge in producer.edges)

    entity = extract_file(_ctx(java / "OrderEntity.java", JAKARTA))
    tables = {node.qualified_name for node in entity.nodes if node.kind == NodeKind.DB_TABLE}
    assert "jakarta_orders" in tables

    persistence = extract_file(
        _ctx(JAKARTA / "src/main/resources/META-INF/persistence.xml", JAKARTA)
    )
    persisted = {
        node.qualified_name for node in persistence.nodes if node.kind == NodeKind.DB_TABLE
    }
    assert "jakarta_orders" in persisted

    messaging = extract_file(_ctx(java / "OrderMessaging.java", JAKARTA))
    topics = {node.name for node in messaging.nodes if node.kind == NodeKind.KAFKA_TOPIC}
    assert "orders.created" in topics
    assert "billing.created" in topics

    jobs = extract_file(_ctx(java / "OrderTimers.java", JAKARTA))
    scheduled = {node.name: node for node in jobs.nodes if node.kind == NodeKind.SCHEDULED_JOB}
    assert scheduled["nightly"].extra.get("framework") == "ejb-timer"
    assert scheduled["nightly"].extra.get("hour") == "2"
    assert scheduled["nightly"].extra.get("minute") == "30"


def test_jakarta_mdb_and_client_link_across_repos(tmp_path: Path) -> None:
    _clear_caches()
    db_url = f"sqlite:///{tmp_path / 'jakarta.db'}"
    config = load_config(config_path=MULTI / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        http_links = []
        for edge in store.list_edges(kind=EdgeKind.HTTP_CALLS):
            src = store.get_node(edge.src)
            dst = store.get_node(edge.dst)
            if src and dst:
                http_links.append((src.repo, dst.repo, dst.extra.get("path")))
        assert ("jakarta-billing", "quarkus-catalog", "/api/items/{}") in http_links

        jms_producers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.JMS_SENDS)
            if store.get_node(edge.src)
            and store.get_node(edge.dst)
            and store.get_node(edge.dst).name == "orders.queue"
        }
        jms_consumers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.JMS_CONSUMES)
            if store.get_node(edge.src)
            and store.get_node(edge.dst)
            and store.get_node(edge.dst).name == "orders.queue"
        }
        assert "spring-orders" in jms_producers
        assert "jakarta-billing" in jms_consumers

        queries = QueryService(store)
        http_impact = queries.impact_of_diff(
            repo="quarkus-catalog",
            changed_files=["src/main/java/com/example/catalog/CatalogResource.java"],
        )
        assert "error" not in http_impact
        assert "jakarta-billing" in {item["repo"] for item in http_impact["impacted_repos"]}

        jms_impact = queries.impact_of_diff(
            repo="spring-orders",
            changed_files=["src/main/java/com/example/orders/OrderPublisher.java"],
        )
        assert "error" not in jms_impact
        assert "jakarta-billing" in {item["repo"] for item in jms_impact["impacted_repos"]}
    finally:
        store.close()
