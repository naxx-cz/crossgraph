from __future__ import annotations

from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.store import GraphStore


def test_scan_extracts_symbols_across_repos(scanned_store: GraphStore) -> None:
    symbols = scanned_store.list_nodes(kind=NodeKind.SYMBOL)
    names = {(node.repo, node.name) for node in symbols}
    assert ("frontend", "listOrders") in names
    assert ("order-service", "OrderController") in names
    assert ("inventory-service", "get_inventory") in names
    assert ("fulfillment", "main") in names
    repos = {node.name for node in scanned_store.list_nodes(kind=NodeKind.REPOSITORY)}
    assert repos == {"frontend", "order-service", "inventory-service", "fulfillment"}


def test_cross_repo_http_sql_kafka_rabbit_links(scanned_store: GraphStore) -> None:
    http_edges = scanned_store.list_edges(kind=EdgeKind.HTTP_CALLS)
    assert http_edges, "expected HTTP_CALLS links between frontend/order-service/inventory"
    kafka_produces = scanned_store.list_edges(kind=EdgeKind.KAFKA_PRODUCES)
    kafka_consumes = scanned_store.list_edges(kind=EdgeKind.KAFKA_CONSUMES)
    assert kafka_produces and kafka_consumes
    topics = scanned_store.list_nodes(kind=NodeKind.KAFKA_TOPIC)
    assert any(topic.name == "order-events" for topic in topics)
    tables = {node.qualified_name for node in scanned_store.list_nodes(kind=NodeKind.DB_TABLE)}
    assert "orders" in tables
    sql_reads = scanned_store.list_edges(kind=EdgeKind.SQL_READS)
    sql_writes = scanned_store.list_edges(kind=EdgeKind.SQL_WRITES)
    assert sql_reads and sql_writes
    queues = scanned_store.list_nodes(kind=NodeKind.RABBITMQ_QUEUE)
    assert any(queue.name == "orders.queue" for queue in queues)
    assert scanned_store.list_edges(kind=EdgeKind.RABBITMQ_CONSUMES)
    assert scanned_store.list_edges(kind=EdgeKind.RABBITMQ_PUBLISHES)


def test_trace_and_blast_radius(scanned_store: GraphStore) -> None:
    queries = QueryService(scanned_store)
    trace = queries.trace_cross_repo("GET /api/orders")
    assert "error" not in trace
    assert "frontend" in trace["repos"] or "order-service" in trace["repos"]
    blast = queries.blast_radius("orders")
    assert "error" not in blast
    affected = set(blast["affected_repos"])
    assert "order-service" in affected
    assert "inventory-service" in affected
    topic_blast = queries.blast_radius("order-events")
    topic_repos = set(topic_blast["affected_repos"])
    assert "order-service" in topic_repos
    assert "inventory-service" in topic_repos or "fulfillment" in topic_repos
    queue_blast = queries.blast_radius("orders.queue")
    assert "inventory-service" in queue_blast["affected_repos"]


def test_search_and_sqlite_roundtrip(scanned_store: GraphStore) -> None:
    hits = scanned_store.search("OrderController")
    assert any(node.name == "OrderController" for node in hits)
    queries = QueryService(scanned_store)
    context = queries.get_symbol_context("OrderController")
    assert context["node"]["name"] == "OrderController"
    repos = queries.list_repos()
    assert len(repos) == 4
    boundaries = queries.list_boundaries(kind=NodeKind.HTTP_ENDPOINT)
    assert any(item["extra"]["path"] == "/api/orders" for item in boundaries)
