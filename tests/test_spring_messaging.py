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
SPRING = FIXTURES / "spring-messaging"
MULTI = FIXTURES / "spring-messaging-multi-repo"


def _ctx(path: Path, repo_root: Path, repo: str = "spring-messaging") -> FileContext:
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


def _names(path: Path, kind: NodeKind, edge: EdgeKind | None = None) -> set[str]:
    extraction = extract_file(_ctx(path, SPRING))
    if edge is None:
        return {node.name for node in extraction.nodes if node.kind == kind}
    ids = {item.dst for item in extraction.edges if item.kind == edge}
    return {node.name for node in extraction.nodes if node.id in ids}


def test_spring_kafka_listeners_and_template() -> None:
    consumers = SPRING / "src/main/java/com/example/orders/OrderConsumers.java"
    consumed = _names(consumers, NodeKind.KAFKA_TOPIC, EdgeKind.KAFKA_CONSUMES)
    assert "orders.created" in consumed
    assert "orders.retry" in consumed
    assert "orders\\..*" in consumed

    publishers = SPRING / "src/main/java/com/example/orders/OrderPublishers.java"
    produced = _names(publishers, NodeKind.KAFKA_TOPIC, EdgeKind.KAFKA_PRODUCES)
    assert "orders.created" in produced


def test_spring_jms_and_rabbit() -> None:
    jms_listener = SPRING / "src/main/java/com/example/orders/OrderJmsListener.java"
    assert "orders.jms" in _names(jms_listener, NodeKind.JMS_DESTINATION, EdgeKind.JMS_CONSUMES)
    publishers = SPRING / "src/main/java/com/example/orders/OrderPublishers.java"
    assert "orders.jms" in _names(publishers, NodeKind.JMS_DESTINATION, EdgeKind.JMS_SENDS)

    rabbit = SPRING / "src/main/java/com/example/orders/OrderRabbit.java"
    consumed = _names(rabbit, NodeKind.RABBITMQ_QUEUE, EdgeKind.RABBITMQ_CONSUMES)
    assert "orders.queue" in consumed
    assert "orders.audit" in consumed
    assert "orders.bound" in consumed
    extraction = extract_file(_ctx(rabbit, SPRING))
    assert any(
        node.kind == NodeKind.RABBITMQ_EXCHANGE and node.name == "orders.exchange"
        for node in extraction.nodes
    )
    assert any(edge.kind == EdgeKind.RABBITMQ_PUBLISHES for edge in extraction.edges)
    assert any(
        node.kind == NodeKind.RABBITMQ_QUEUE and node.extra.get("routing_key") == "order.created"
        for node in extraction.nodes
    )


def test_spring_cloud_stream_functional_and_legacy_listener() -> None:
    stream = SPRING / "src/main/java/com/example/orders/OrderStream.java"
    consumed = _names(stream, NodeKind.KAFKA_TOPIC, EdgeKind.KAFKA_CONSUMES)
    assert "orders.created" in consumed


def test_spring_messaging_cross_repo_link_and_impact_diff(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'spring-messaging.db'}"
    config = load_config(config_path=MULTI / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        topics = {node.name for node in store.list_nodes(kind=NodeKind.KAFKA_TOPIC)}
        destinations = {node.name for node in store.list_nodes(kind=NodeKind.JMS_DESTINATION)}
        queues = {node.name for node in store.list_nodes(kind=NodeKind.RABBITMQ_QUEUE)}
        assert "orders.created" in topics
        assert "orders.jms" in destinations
        assert "orders.queue" in queues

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
        assert "order-service" in kafka_producers
        assert "inventory-service" in kafka_consumers

        jms_producers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.JMS_SENDS)
            if store.get_node(edge.src)
        }
        jms_consumers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.JMS_CONSUMES)
            if store.get_node(edge.src)
        }
        assert "order-service" in jms_producers
        assert "inventory-service" in jms_consumers

        rabbit_consumers = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.RABBITMQ_CONSUMES)
            if store.get_node(edge.src)
        }
        assert "inventory-service" in rabbit_consumers

        queries = QueryService(store)
        flow = queries.explain_flow("orders.created", direction="downstream", max_depth=4)
        consume_hops = [hop for hop in flow["hops"] if hop["edge_type"] == "KAFKA_CONSUMES"]
        assert consume_hops
        assert all(hop["from_node"] == "orders.created" for hop in consume_hops)
        assert any(hop["to_repo"] == "inventory-service" for hop in consume_hops)

        impact = queries.impact_of_diff(
            repo="order-service",
            changed_files=["src/main/java/com/example/orders/OrderPublishers.java"],
        )
        assert "error" not in impact
        impacted = {item["repo"] for item in impact["impacted_repos"]}
        assert "order-service" in impacted
        assert "inventory-service" in impacted
        inventory = next(
            item for item in impact["impacted_repos"] if item["repo"] == "inventory-service"
        )
        assert {"KAFKA_PRODUCES", "KAFKA_CONSUMES"} & set(inventory["edge_types"]) or any(
            "orders.created" in boundary for boundary in inventory["boundaries"]
        )
    finally:
        store.close()
