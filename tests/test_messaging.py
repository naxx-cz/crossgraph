from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures"


def _ctx(path: Path, repo: str = "sample", repo_root: Path | None = None) -> FileContext:
    source = path.read_text(encoding="utf-8")
    root = repo_root or path.parent
    relative = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
    return FileContext(
        repo=repo,
        repo_root=root,
        path=path,
        relative_path=relative,
        language=language_for_path(path.name),
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def test_java_kafka_and_rabbit_producers() -> None:
    kafka = extract_file(
        _ctx(
            FIXTURES / "multi-repo/order-service/src/main/java/com/example/orders/OrderEvents.java",
            repo_root=FIXTURES / "multi-repo/order-service",
        )
    )
    rabbit = extract_file(
        _ctx(
            FIXTURES
            / "multi-repo/order-service/src/main/java/com/example/orders/OrderNotifications.java",
            repo_root=FIXTURES / "multi-repo/order-service",
        )
    )
    assert any(
        node.kind == NodeKind.KAFKA_TOPIC and node.name == "order-events" for node in kafka.nodes
    )
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in kafka.edges)
    assert any(
        node.kind == NodeKind.RABBITMQ_EXCHANGE and node.name == "orders.exchange"
        for node in rabbit.nodes
    )
    assert any(edge.kind == EdgeKind.RABBITMQ_PUBLISHES for edge in rabbit.edges)


def test_python_and_go_consumers() -> None:
    python = extract_file(_ctx(FIXTURES / "multi-repo/inventory-service/app/messaging.py"))
    go = extract_file(_ctx(FIXTURES / "multi-repo/fulfillment/main.go"))
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in python.edges)
    assert any(
        node.kind == NodeKind.RABBITMQ_QUEUE and node.name == "orders.queue"
        for node in python.nodes
    )
    assert any(edge.kind == EdgeKind.RABBITMQ_CONSUMES for edge in python.edges)
    assert any(
        node.kind == NodeKind.KAFKA_TOPIC and node.name == "order-events" for node in go.nodes
    )
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in go.edges)
