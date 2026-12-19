from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "messaging-multi-repo"


def test_cross_language_messaging_links(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        topics = {node.name: node for node in store.list_nodes(kind=NodeKind.KAFKA_TOPIC)}
        assert "order-events" in topics
        assert "orders.raw" in topics
        assert "inventory-events" in topics

        produces = store.list_edges(kind=EdgeKind.KAFKA_PRODUCES)
        consumes = store.list_edges(kind=EdgeKind.KAFKA_CONSUMES)
        produce_repos = {
            store.get_node(edge.src).repo
            for edge in produces
            if store.get_node(edge.src) and topics["order-events"].id == edge.dst
        }
        consume_repos = {
            store.get_node(edge.src).repo
            for edge in consumes
            if store.get_node(edge.src) and topics["order-events"].id == edge.dst
        }
        assert "streams-java" in produce_repos
        assert "python-inventory" in consume_repos
        assert "go-fulfillment" in consume_repos
        assert "contracts" in consume_repos

        exchanges = store.list_nodes(kind=NodeKind.RABBITMQ_EXCHANGE)
        assert any(node.name == "orders.notify" for node in exchanges)
        queues = store.list_nodes(kind=NodeKind.RABBITMQ_QUEUE)
        assert any(node.name == "notify.queue" for node in queues)

        subjects = store.list_nodes(kind=NodeKind.NATS_SUBJECT)
        assert any(node.name == "orders.created" for node in subjects)
        nats_pubs = store.list_edges(kind=EdgeKind.NATS_PUBLISHES)
        nats_subs = store.list_edges(kind=EdgeKind.NATS_CONSUMES)
        assert nats_pubs and nats_subs
        nats_repos = {
            store.get_node(edge.src).repo
            for edge in (*nats_pubs, *nats_subs)
            if store.get_node(edge.src)
        }
        assert {"python-inventory", "go-fulfillment", "node-gateway"} <= nats_repos

        sqs = store.list_nodes(kind=NodeKind.SQS_QUEUE)
        sns = store.list_nodes(kind=NodeKind.SNS_TOPIC)
        assert any(node.name == "orders-queue" for node in sqs)
        assert any(node.name == "orders-topic" for node in sns)
        assert store.list_edges(kind=EdgeKind.SQS_SENDS)
        assert store.list_edges(kind=EdgeKind.SQS_CONSUMES)
        assert store.list_edges(kind=EdgeKind.SNS_PUBLISHES)

        queries = QueryService(store)
        boundaries = queries.list_boundaries(kind=NodeKind.NATS_SUBJECT)
        assert any(item["name"] == "orders.created" for item in boundaries)
        sqs_boundaries = queries.list_boundaries(kind="sqs_queue")
        assert any(item["name"] == "orders-queue" for item in sqs_boundaries)

        trace = queries.trace_cross_repo("order-events")
        assert "streams-java" in trace["repos"]
        assert "python-inventory" in trace["repos"] or "go-fulfillment" in trace["repos"]

        blast = queries.blast_radius("order-events")
        affected = set(blast["affected_repos"])
        assert "streams-java" in affected
        assert "python-inventory" in affected
        assert "go-fulfillment" in affected

        nats_blast = queries.blast_radius("orders.created")
        assert "python-inventory" in nats_blast["affected_repos"]
        assert "go-fulfillment" in nats_blast["affected_repos"]
        assert "node-gateway" in nats_blast["affected_repos"]
    finally:
        store.close()
