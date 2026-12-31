"""Shared helpers for emitting messaging boundary nodes and edges."""

from __future__ import annotations

from crossgraph.extract.base import Extraction
from crossgraph.ids import (
    jms_destination_id,
    kafka_topic_id,
    nats_subject_id,
    rabbitmq_exchange_id,
    rabbitmq_queue_id,
    sns_topic_id,
    sqs_queue_id,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def add_kafka(
    result: Extraction,
    owner: str,
    topic: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    topic = topic.strip()
    if not topic:
        return
    node_extra = {"topic": topic}
    if extra:
        node_extra.update(extra)
    node = Node(
        id=kafka_topic_id(topic),
        kind=NodeKind.KAFKA_TOPIC,
        name=topic,
        qualified_name=topic,
        extra=node_extra,
    )
    result.nodes.append(node)
    kind = EdgeKind.KAFKA_PRODUCES if role == "produce" else EdgeKind.KAFKA_CONSUMES
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_rabbit_queue(
    result: Extraction,
    owner: str,
    queue: str,
    role: str | None,
    line: int,
    extra: dict | None = None,
) -> None:
    queue = queue.strip()
    if not queue:
        return
    node_extra = {"queue": queue}
    if extra:
        node_extra.update(extra)
    node = Node(
        id=rabbitmq_queue_id(queue),
        kind=NodeKind.RABBITMQ_QUEUE,
        name=queue,
        qualified_name=queue,
        extra=node_extra,
    )
    result.nodes.append(node)
    if role is None:
        return
    kind = EdgeKind.RABBITMQ_PUBLISHES if role == "produce" else EdgeKind.RABBITMQ_CONSUMES
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_rabbit_exchange(
    result: Extraction,
    owner: str,
    exchange: str,
    role: str | None,
    line: int,
    extra: dict | None = None,
) -> None:
    exchange = exchange.strip()
    if not exchange:
        return
    node_extra = {"exchange": exchange}
    if extra:
        node_extra.update(extra)
    node = Node(
        id=rabbitmq_exchange_id(exchange),
        kind=NodeKind.RABBITMQ_EXCHANGE,
        name=exchange,
        qualified_name=exchange,
        extra=node_extra,
    )
    result.nodes.append(node)
    if role is None:
        return
    kind = EdgeKind.RABBITMQ_PUBLISHES if role == "produce" else EdgeKind.RABBITMQ_CONSUMES
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_jms(
    result: Extraction,
    owner: str,
    destination: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    destination = destination.strip()
    if not destination:
        return
    node = Node(
        id=jms_destination_id(destination),
        kind=NodeKind.JMS_DESTINATION,
        name=destination,
        qualified_name=destination,
        extra={"destination": destination},
    )
    result.nodes.append(node)
    kind = EdgeKind.JMS_SENDS if role == "produce" else EdgeKind.JMS_CONSUMES
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_nats(
    result: Extraction,
    owner: str,
    subject: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    subject = subject.strip()
    if not subject:
        return
    node = Node(
        id=nats_subject_id(subject),
        kind=NodeKind.NATS_SUBJECT,
        name=subject,
        qualified_name=subject,
        extra={"subject": subject},
    )
    result.nodes.append(node)
    kind = EdgeKind.NATS_PUBLISHES if role == "produce" else EdgeKind.NATS_CONSUMES
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_sqs(
    result: Extraction,
    owner: str,
    queue: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    queue = normalize_sqs_queue(queue)
    if not queue:
        return
    node = Node(
        id=sqs_queue_id(queue),
        kind=NodeKind.SQS_QUEUE,
        name=queue,
        qualified_name=queue,
        extra={"queue": queue},
    )
    result.nodes.append(node)
    kind = EdgeKind.SQS_SENDS if role == "produce" else EdgeKind.SQS_CONSUMES
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_sns(
    result: Extraction,
    owner: str,
    topic: str,
    line: int,
    extra: dict | None = None,
) -> None:
    topic = normalize_sns_topic(topic)
    if not topic:
        return
    node = Node(
        id=sns_topic_id(topic),
        kind=NodeKind.SNS_TOPIC,
        name=topic,
        qualified_name=topic,
        extra={"topic": topic},
    )
    result.nodes.append(node)
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.SNS_PUBLISHES, extra=payload))


def normalize_sqs_queue(value: str) -> str:
    cleaned = value.strip().strip("'\"")
    if not cleaned:
        return ""
    if "/" in cleaned:
        return cleaned.rstrip("/").rsplit("/", 1)[-1]
    return cleaned


def normalize_sns_topic(value: str) -> str:
    cleaned = value.strip().strip("'\"")
    if not cleaned:
        return ""
    if ":" in cleaned:
        return cleaned.rsplit(":", 1)[-1]
    return cleaned


def quoted_strings(fragment: str) -> list[str]:
    values: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escape = False
    for char in fragment:
        if quote is None:
            if char in {'"', "'", "`"}:
                quote = char
                current = []
            continue
        if escape:
            current.append(char)
            escape = False
            continue
        if char == "\\":
            escape = True
            continue
        if char == quote:
            values.append("".join(current))
            quote = None
            continue
        current.append(char)
    return values
