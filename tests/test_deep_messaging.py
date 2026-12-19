from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.messaging.asyncapi import extract_asyncapi
from crossgraph.extract.messaging.aws import extract_aws_messaging
from crossgraph.extract.messaging.deep import extract_deep_messaging
from crossgraph.extract.messaging.kafka_clients import extract_kafka_clients
from crossgraph.extract.messaging.kafka_streams import extract_kafka_streams
from crossgraph.extract.messaging.nats import extract_nats
from crossgraph.extract.messaging.rabbitmq import extract_polyglot_rabbitmq
from crossgraph.extract.messaging.spring_cloud_stream import extract_spring_cloud_stream
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "messaging-deep"


def _ctx(
    source: str,
    *,
    name: str,
    repo_root: Path | None = None,
    repo: str = "sample",
) -> FileContext:
    path = (repo_root or FIXTURES) / name
    return FileContext(
        repo=repo,
        repo_root=repo_root or FIXTURES,
        path=path,
        relative_path=name,
        language=language_for_path(name),
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def _topics(extraction, kind=EdgeKind.KAFKA_PRODUCES) -> set[str]:
    ids = {edge.dst for edge in extraction.edges if edge.kind == kind}
    return {node.name for node in extraction.nodes if node.id in ids}


def test_kafka_streams_topology_bindings() -> None:
    source = (FIXTURES / "OrderTopology.java").read_text(encoding="utf-8")
    extraction = extract_kafka_streams(_ctx(source, name="OrderTopology.java"))
    consumed = _topics(extraction, EdgeKind.KAFKA_CONSUMES)
    produced = _topics(extraction, EdgeKind.KAFKA_PRODUCES)
    assert {"orders.raw", "orders.table", "orders.global"} <= consumed
    assert {"order-events", "orders.repartition"} <= produced
    assert "orders.repartition" in consumed


def test_spring_cloud_stream_yaml_and_bridge() -> None:
    yaml_source = (FIXTURES / "application.yml").read_text(encoding="utf-8")
    yaml_extraction = extract_spring_cloud_stream(
        _ctx(yaml_source, name="application.yml", repo_root=FIXTURES)
    )
    assert any(node.name == "order-events" for node in yaml_extraction.nodes)
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in yaml_extraction.edges)
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in yaml_extraction.edges)
    assert any(
        node.kind == NodeKind.RABBITMQ_EXCHANGE and node.name == "orders.notify"
        for node in yaml_extraction.nodes
    )

    java_source = (FIXTURES / "OrderBridge.java").read_text(encoding="utf-8")
    java_extraction = extract_spring_cloud_stream(
        _ctx(java_source, name="OrderBridge.java", repo_root=FIXTURES)
    )
    produced = _topics(java_extraction, EdgeKind.KAFKA_PRODUCES)
    assert "order-events" in produced
    assert "audit-events" in produced


def test_spring_cloud_stream_properties_default_binder() -> None:
    source = (FIXTURES / "application.properties").read_text(encoding="utf-8")
    extraction = extract_spring_cloud_stream(
        _ctx(source, name="application.properties", repo_root=FIXTURES)
    )
    assert any(node.name == "payments.in" for node in extraction.nodes)
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in extraction.edges)


def test_java_native_kafka_clients() -> None:
    source = (FIXTURES / "NativeKafka.java").read_text(encoding="utf-8")
    extraction = extract_kafka_clients(_ctx(source, name="NativeKafka.java"))
    assert "native-orders" in _topics(extraction, EdgeKind.KAFKA_PRODUCES)
    consumed = _topics(extraction, EdgeKind.KAFKA_CONSUMES)
    assert {"native-orders", "native-audit"} <= consumed


def test_python_polyglot_kafka_clients() -> None:
    source = (FIXTURES / "kafka_clients.py").read_text(encoding="utf-8")
    extraction = extract_kafka_clients(_ctx(source, name="kafka_clients.py"))
    produced = _topics(extraction, EdgeKind.KAFKA_PRODUCES)
    consumed = _topics(extraction, EdgeKind.KAFKA_CONSUMES)
    assert {"confluent-orders", "py-orders", "aio-orders"} <= produced
    assert {"confluent-orders", "py-orders", "aio-orders"} <= consumed


def test_go_kafka_clients() -> None:
    source = (FIXTURES / "kafka_clients.go").read_text(encoding="utf-8")
    extraction = extract_kafka_clients(_ctx(source, name="kafka_clients.go"))
    assert "go-orders" in _topics(extraction, EdgeKind.KAFKA_PRODUCES)
    consumed = _topics(extraction, EdgeKind.KAFKA_CONSUMES)
    assert {"go-orders", "sarama-orders"} <= consumed
    assert "sarama-orders" in _topics(extraction, EdgeKind.KAFKA_PRODUCES)


def test_kafkajs_clients() -> None:
    source = (FIXTURES / "kafka_clients.js").read_text(encoding="utf-8")
    extraction = extract_kafka_clients(_ctx(source, name="kafka_clients.js"))
    assert "js-orders" in _topics(extraction, EdgeKind.KAFKA_PRODUCES)
    consumed = _topics(extraction, EdgeKind.KAFKA_CONSUMES)
    assert {"js-orders", "js-audit"} <= consumed


def test_python_rabbitmq_clients() -> None:
    source = (FIXTURES / "rabbit_clients.py").read_text(encoding="utf-8")
    extraction = extract_polyglot_rabbitmq(_ctx(source, name="rabbit_clients.py"))
    assert any(node.kind == NodeKind.RABBITMQ_QUEUE and node.name == "orders.queue" for node in extraction.nodes)
    assert any(
        node.kind == NodeKind.RABBITMQ_EXCHANGE and node.name == "orders.exchange"
        for node in extraction.nodes
    )
    assert any(edge.kind == EdgeKind.RABBITMQ_PUBLISHES for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.RABBITMQ_CONSUMES for edge in extraction.edges)


def test_js_and_go_rabbitmq_clients() -> None:
    js = extract_polyglot_rabbitmq(
        _ctx((FIXTURES / "rabbit_clients.js").read_text(encoding="utf-8"), name="rabbit_clients.js")
    )
    go = extract_polyglot_rabbitmq(
        _ctx((FIXTURES / "rabbit_clients.go").read_text(encoding="utf-8"), name="rabbit_clients.go")
    )
    assert any(node.name == "notify.queue" for node in js.nodes)
    assert any(edge.kind == EdgeKind.RABBITMQ_CONSUMES for edge in js.edges)
    assert any(edge.kind == EdgeKind.RABBITMQ_PUBLISHES for edge in js.edges)
    assert any(node.name == "go.queue" for node in go.nodes)
    assert any(edge.kind == EdgeKind.RABBITMQ_PUBLISHES for edge in go.edges)
    assert any(edge.kind == EdgeKind.RABBITMQ_CONSUMES for edge in go.edges)


def test_nats_across_languages() -> None:
    samples = {
        "nats_client.go": "orders.created",
        "nats_client.py": "orders.created",
        "nats_client.js": "orders.created",
        "NatsClient.java": "orders.created",
    }
    for name, subject in samples.items():
        extraction = extract_nats(_ctx((FIXTURES / name).read_text(encoding="utf-8"), name=name))
        assert any(node.kind == NodeKind.NATS_SUBJECT and node.name == subject for node in extraction.nodes)
        assert any(edge.kind == EdgeKind.NATS_PUBLISHES for edge in extraction.edges)
        assert any(edge.kind == EdgeKind.NATS_CONSUMES for edge in extraction.edges)


def test_aws_sqs_sns_clients() -> None:
    python = extract_aws_messaging(
        _ctx((FIXTURES / "aws_clients.py").read_text(encoding="utf-8"), name="aws_clients.py")
    )
    java = extract_aws_messaging(
        _ctx((FIXTURES / "AwsClients.java").read_text(encoding="utf-8"), name="AwsClients.java")
    )
    js = extract_aws_messaging(
        _ctx((FIXTURES / "aws_clients.js").read_text(encoding="utf-8"), name="aws_clients.js")
    )
    go = extract_aws_messaging(
        _ctx((FIXTURES / "aws_clients.go").read_text(encoding="utf-8"), name="aws_clients.go")
    )
    for extraction in (python, java, js, go):
        assert any(node.kind == NodeKind.SQS_QUEUE and node.name == "orders-queue" for node in extraction.nodes)
        assert any(edge.kind == EdgeKind.SQS_SENDS for edge in extraction.edges)
        assert any(node.kind == NodeKind.SNS_TOPIC and node.name == "orders-topic" for node in extraction.nodes)
        assert any(edge.kind == EdgeKind.SNS_PUBLISHES for edge in extraction.edges)
    listener = extract_aws_messaging(
        _ctx((FIXTURES / "SqsWorker.java").read_text(encoding="utf-8"), name="SqsWorker.java")
    )
    assert any(edge.kind == EdgeKind.SQS_CONSUMES for edge in listener.edges)
    assert any(node.name == "orders-queue" for node in listener.nodes)


def test_asyncapi_v2_and_v3() -> None:
    v2 = extract_asyncapi(
        _ctx((FIXTURES / "asyncapi.yaml").read_text(encoding="utf-8"), name="asyncapi.yaml")
    )
    v3 = extract_asyncapi(
        _ctx((FIXTURES / "asyncapi-v3.yml").read_text(encoding="utf-8"), name="asyncapi-v3.yml")
    )
    json_spec = extract_asyncapi(
        _ctx((FIXTURES / "asyncapi.json").read_text(encoding="utf-8"), name="asyncapi.json")
    )
    assert any(node.kind == NodeKind.KAFKA_TOPIC and node.name == "order-events" for node in v2.nodes)
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in v2.edges)
    assert any(node.kind == NodeKind.NATS_SUBJECT and node.name == "orders.created" for node in v3.nodes)
    assert any(edge.kind == EdgeKind.NATS_CONSUMES for edge in v3.edges)
    assert any(node.kind == NodeKind.SQS_QUEUE and node.name == "orders-queue" for node in json_spec.nodes)


def test_pipeline_includes_deep_extractors() -> None:
    source = (FIXTURES / "OrderTopology.java").read_text(encoding="utf-8")
    extraction = extract_file(_ctx(source, name="OrderTopology.java"))
    assert any(node.name == "orders.raw" for node in extraction.nodes)
    deep = extract_deep_messaging(_ctx(source, name="OrderTopology.java"))
    assert deep.nodes
