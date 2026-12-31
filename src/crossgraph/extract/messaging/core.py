"""Kafka and RabbitMQ producer/consumer extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.ids import (
    file_id,
    kafka_topic_id,
    rabbitmq_exchange_id,
    rabbitmq_queue_id,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

KAFKA_LISTENER = re.compile(
    r"""@KafkaListener\s*\(\s*(?:topics\s*=\s*)?(?:\{\s*)?[\"'](?P<topic>[^\"']+)[\"']""",
)
KAFKA_SEND = re.compile(
    r"""(?:kafkaTemplate|KafkaTemplate|producer|Producer)\s*\.\s*(?:send|sendDefault)\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
KAFKA_PY_CONSUMER = re.compile(
    r"""KafkaConsumer\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
KAFKA_PY_SEND = re.compile(
    r"""(?:producer|KafkaProducer)\s*\.\s*send\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
KAFKA_JS_TOPIC = re.compile(
    r"""topic\s*:\s*[\"'`](?P<topic>[^\"'`]+)[\"'`]""",
)
KAFKA_GO_TOPIC = re.compile(
    r"""Topic\s*:\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
KAFKA_SUBSCRIBE = re.compile(
    r"""subscribe\s*\(\s*(?:\{\s*topics?\s*:\s*)?\[?\s*[\"'`](?P<topic>[^\"'`]+)[\"'`]""",
)

RABBIT_LISTENER = re.compile(
    r"""@RabbitListener\s*\(\s*(?:queues\s*=\s*)?(?:\{\s*)?[\"'](?P<queue>[^\"']+)[\"']""",
)
RABBIT_SEND = re.compile(
    r"""(?:rabbitTemplate|RabbitTemplate)\s*\.\s*(?:convertAndSend|send)\s*\(\s*[\"'](?P<exchange>[^\"']+)[\"']\s*,\s*[\"'](?P<routing>[^\"']+)[\"']""",
)
RABBIT_QUEUE = re.compile(
    r"""(?:Queue|queue_declare|assertQueue)\s*\(\s*[\"'](?P<queue>[^\"']+)[\"']""",
)
RABBIT_BIND = re.compile(
    r"""(?:queue_bind|bindQueue)\s*\([^)]*?[\"'](?P<queue>[^\"']+)[\"'][^)]*?[\"'](?P<exchange>[^\"']+)[\"'](?:[^)]*?[\"'](?P<routing>[^\"']+)[\"'])?""",
)
RABBIT_PUBLISH = re.compile(
    r"""(?:basic_publish|publish)\s*\(\s*(?:exchange\s*=\s*)?[\"'](?P<exchange>[^\"']*)[\"']\s*,\s*(?:routing_key\s*=\s*)?[\"'](?P<routing>[^\"']+)[\"']""",
)
RABBIT_CONSUME = re.compile(
    r"""(?:basic_consume|consume)\s*\(\s*(?:queue\s*=\s*)?[\"'](?P<queue>[^\"']+)[\"']""",
)
RABBIT_EXCHANGE = re.compile(
    r"""(?:Exchange|exchange_declare|assertExchange)\s*\(\s*[\"'](?P<exchange>[^\"']+)[\"']""",
)


def extract_messaging(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    owner = file_id(ctx.repo, ctx.relative_path)

    kafka_hits = [] if ctx.language in {"java", "kotlin"} else _kafka_hits(source)
    for topic, line, role in kafka_hits:
        node = Node(
            id=kafka_topic_id(topic),
            kind=NodeKind.KAFKA_TOPIC,
            name=topic,
            qualified_name=topic,
            extra={"topic": topic},
        )
        result.nodes.append(node)
        kind = EdgeKind.KAFKA_PRODUCES if role == "produce" else EdgeKind.KAFKA_CONSUMES
        result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra={"line": line}))

    if ctx.language in {"java", "kotlin"}:
        queues, exchanges, pubs, cons, line_map = set(), set(), [], [], {}
    else:
        queues, exchanges, pubs, cons, line_map = _rabbit_hits(source)
    for queue in queues:
        result.nodes.append(
            Node(
                id=rabbitmq_queue_id(queue),
                kind=NodeKind.RABBITMQ_QUEUE,
                name=queue,
                qualified_name=queue,
                extra={"queue": queue},
            )
        )
    for exchange in exchanges:
        result.nodes.append(
            Node(
                id=rabbitmq_exchange_id(exchange),
                kind=NodeKind.RABBITMQ_EXCHANGE,
                name=exchange,
                qualified_name=exchange,
                extra={"exchange": exchange},
            )
        )
    for queue, line in cons:
        qid = rabbitmq_queue_id(queue)
        if not any(node.id == qid for node in result.nodes):
            result.nodes.append(
                Node(
                    id=qid,
                    kind=NodeKind.RABBITMQ_QUEUE,
                    name=queue,
                    qualified_name=queue,
                    extra={"queue": queue},
                )
            )
        result.edges.append(
            Edge(src=owner, dst=qid, kind=EdgeKind.RABBITMQ_CONSUMES, extra={"line": line})
        )
    for exchange, routing, line in pubs:
        if exchange:
            eid = rabbitmq_exchange_id(exchange)
            if not any(node.id == eid for node in result.nodes):
                result.nodes.append(
                    Node(
                        id=eid,
                        kind=NodeKind.RABBITMQ_EXCHANGE,
                        name=exchange,
                        qualified_name=exchange,
                        extra={"exchange": exchange},
                    )
                )
            result.edges.append(
                Edge(
                    src=owner,
                    dst=eid,
                    kind=EdgeKind.RABBITMQ_PUBLISHES,
                    extra={"line": line, "routing_key": routing},
                )
            )
        # Direct-to-queue publish uses the default exchange and routing key = queue name.
        queue_name = routing if not exchange else None
        if queue_name:
            qid = rabbitmq_queue_id(queue_name)
            if not any(node.id == qid for node in result.nodes):
                result.nodes.append(
                    Node(
                        id=qid,
                        kind=NodeKind.RABBITMQ_QUEUE,
                        name=queue_name,
                        qualified_name=queue_name,
                        extra={"queue": queue_name},
                    )
                )
            result.edges.append(
                Edge(
                    src=owner,
                    dst=qid,
                    kind=EdgeKind.RABBITMQ_PUBLISHES,
                    extra={"line": line, "routing_key": routing},
                )
            )
        elif routing:
            # Remember routing keys on the file via a queue named after the routing key
            # when a consumer later binds the same key. The linker also matches queues.
            result.edges.append(
                Edge(
                    src=owner,
                    dst=rabbitmq_exchange_id(exchange) if exchange else owner,
                    kind=EdgeKind.RABBITMQ_PUBLISHES,
                    extra={"line": line, "routing_key": routing, "exchange": exchange},
                )
            )
    # Binding metadata is stored on queue nodes when present.
    for queue, exchange, routing in _rabbit_bindings(source):
        qid = rabbitmq_queue_id(queue)
        for node in result.nodes:
            if node.id == qid:
                node.extra["exchange"] = exchange
                node.extra["routing_key"] = routing
    _ = line_map
    return result


def _kafka_hits(source: str) -> list[tuple[str, int, str]]:
    hits: list[tuple[str, int, str]] = []
    patterns = (
        (KAFKA_LISTENER, "consume"),
        (KAFKA_SEND, "produce"),
        (KAFKA_PY_CONSUMER, "consume"),
        (KAFKA_PY_SEND, "produce"),
        (KAFKA_SUBSCRIBE, "consume"),
        (KAFKA_GO_TOPIC, "consume"),
    )
    for pattern, role in patterns:
        for match in pattern.finditer(source):
            topic = match.group("topic")
            line = source[: match.start()].count("\n") + 1
            # kafka-go ReaderConfig is consume; Writer Topic is produce.
            resolved_role = role
            if pattern is KAFKA_GO_TOPIC:
                window = source[max(0, match.start() - 80) : match.start()]
                resolved_role = "produce" if "Writer" in window else "consume"
            hits.append((topic, line, resolved_role))
    if "kafkajs" in source or "Kafka" in source:
        for match in KAFKA_JS_TOPIC.finditer(source):
            topic = match.group("topic")
            line = source[: match.start()].count("\n") + 1
            window = source[max(0, match.start() - 120) : match.end() + 40]
            role = "consume" if "subscribe" in window or "consumer" in window else "produce"
            hits.append((topic, line, role))
    return hits


def _rabbit_hits(
    source: str,
) -> tuple[set[str], set[str], list[tuple[str, str, int]], list[tuple[str, int]], dict[str, int]]:
    queues: set[str] = set()
    exchanges: set[str] = set()
    pubs: list[tuple[str, str, int]] = []
    cons: list[tuple[str, int]] = []
    lines: dict[str, int] = {}
    for match in RABBIT_LISTENER.finditer(source):
        queue = match.group("queue")
        queues.add(queue)
        line = source[: match.start()].count("\n") + 1
        cons.append((queue, line))
    for match in RABBIT_QUEUE.finditer(source):
        queues.add(match.group("queue"))
    for match in RABBIT_EXCHANGE.finditer(source):
        exchanges.add(match.group("exchange"))
    for match in RABBIT_SEND.finditer(source):
        line = source[: match.start()].count("\n") + 1
        pubs.append((match.group("exchange"), match.group("routing"), line))
        exchanges.add(match.group("exchange"))
    for match in RABBIT_PUBLISH.finditer(source):
        line = source[: match.start()].count("\n") + 1
        pubs.append((match.group("exchange"), match.group("routing"), line))
        if match.group("exchange"):
            exchanges.add(match.group("exchange"))
    for match in RABBIT_CONSUME.finditer(source):
        queue = match.group("queue")
        queues.add(queue)
        line = source[: match.start()].count("\n") + 1
        cons.append((queue, line))
    return queues, exchanges, pubs, cons, lines


def _rabbit_bindings(source: str) -> list[tuple[str, str, str]]:
    bindings: list[tuple[str, str, str]] = []
    for match in RABBIT_BIND.finditer(source):
        bindings.append(
            (match.group("queue"), match.group("exchange"), match.group("routing") or "")
        )
    return bindings
