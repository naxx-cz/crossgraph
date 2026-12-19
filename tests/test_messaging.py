from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.messaging import extract_messaging
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures"


def _ctx(path: Path, repo: str = "sample") -> FileContext:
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


def test_java_kafka_and_rabbit_producers() -> None:
    kafka = extract_messaging(
        _ctx(FIXTURES / "multi-repo/order-service/src/main/java/com/example/orders/OrderEvents.java")
    )
    rabbit = extract_messaging(
        _ctx(
            FIXTURES
            / "multi-repo/order-service/src/main/java/com/example/orders/OrderNotifications.java"
        )
    )
    assert any(node.kind == NodeKind.KAFKA_TOPIC and node.name == "order-events" for node in kafka.nodes)
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in kafka.edges)
    assert any(
        node.kind == NodeKind.RABBITMQ_EXCHANGE and node.name == "orders.exchange" for node in rabbit.nodes
    )
    assert any(edge.kind == EdgeKind.RABBITMQ_PUBLISHES for edge in rabbit.edges)


def test_python_and_go_consumers() -> None:
    python = extract_messaging(_ctx(FIXTURES / "multi-repo/inventory-service/app/messaging.py"))
    go = extract_messaging(_ctx(FIXTURES / "multi-repo/fulfillment/main.go"))
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in python.edges)
    assert any(node.kind == NodeKind.RABBITMQ_QUEUE and node.name == "orders.queue" for node in python.nodes)
    assert any(edge.kind == EdgeKind.RABBITMQ_CONSUMES for edge in python.edges)
    assert any(node.kind == NodeKind.KAFKA_TOPIC and node.name == "order-events" for node in go.nodes)
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in go.edges)
