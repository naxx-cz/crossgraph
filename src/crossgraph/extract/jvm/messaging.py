"""Micronaut and MicroProfile / SmallRye messaging extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import line_of
from crossgraph.extract.jvm.annotations import (
    annotation_path,
    first_annotation_path,
    iter_annotations,
)
from crossgraph.extract.jvm.config import (
    load_application_properties,
    load_messaging_config,
    resolve_channel,
    resolve_placeholders,
)
from crossgraph.extract.jvm.jakarta_jms import extract_jakarta_jms
from crossgraph.extract.jvm.spring_messaging import extract_spring_messaging
from crossgraph.ids import (
    file_id,
    kafka_topic_id,
    rabbitmq_exchange_id,
    rabbitmq_queue_id,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

INCOMING = re.compile(r"""@Incoming\s*\(\s*[\"'](?P<channel>[^\"']+)[\"']\s*\)""")
OUTGOING = re.compile(r"""@Outgoing\s*\(\s*[\"'](?P<channel>[^\"']+)[\"']\s*\)""")
CHANNEL = re.compile(r"""@Channel\s*\(\s*[\"'](?P<channel>[^\"']+)[\"']\s*\)""")
EMITTER_SEND = re.compile(r"""(?:emitter|Emitter)\s*\.\s*send\s*\(""")


def extract_jvm_messaging(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in {"java", "kotlin"}:
        return result
    _extract_micronaut_messaging(ctx, result)
    _extract_smallrye_messaging(ctx, result)
    extract_jakarta_jms(ctx, result)
    result.extend(extract_spring_messaging(ctx))
    return result


def _extract_micronaut_messaging(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    owner = file_id(ctx.repo, ctx.relative_path)
    properties = load_application_properties(ctx.repo_root)
    if "@KafkaListener" in source or "@KafkaClient" in source or "@Topic" in source:
        annotations = iter_annotations(source)
        current_role = "consume"
        for name, args, start in annotations:
            if name == "KafkaClient":
                current_role = "produce"
            elif name == "KafkaListener":
                current_role = "consume"
            elif name == "Topic":
                topic = resolve_placeholders(annotation_path(args), properties)
                if topic:
                    _add_kafka(result, owner, topic, current_role, line_of(source, start))
    if "@RabbitListener" in source or "@RabbitClient" in source or "@Queue" in source:
        queues = [
            resolve_placeholders(annotation_path(args), properties)
            for name, args, _start in iter_annotations(source)
            if name == "Queue" and annotation_path(args)
        ]
        bindings = [
            resolve_placeholders(annotation_path(args), properties)
            for name, args, _start in iter_annotations(source)
            if name == "Binding" and annotation_path(args)
        ]
        exchange = resolve_placeholders(first_annotation_path(source, "RabbitClient"), properties)
        if exchange:
            result.nodes.append(
                Node(
                    id=rabbitmq_exchange_id(exchange),
                    kind=NodeKind.RABBITMQ_EXCHANGE,
                    name=exchange,
                    qualified_name=exchange,
                    extra={"exchange": exchange, "framework": "micronaut"},
                )
            )
            result.edges.append(
                Edge(
                    src=owner,
                    dst=rabbitmq_exchange_id(exchange),
                    kind=EdgeKind.RABBITMQ_PUBLISHES,
                    extra={
                        "routing_key": bindings[0] if bindings else "",
                        "framework": "micronaut",
                    },
                )
            )
        for queue in queues:
            result.nodes.append(
                Node(
                    id=rabbitmq_queue_id(queue),
                    kind=NodeKind.RABBITMQ_QUEUE,
                    name=queue,
                    qualified_name=queue,
                    extra={"queue": queue, "framework": "micronaut"},
                )
            )
            kind = (
                EdgeKind.RABBITMQ_CONSUMES
                if "@RabbitListener" in source
                else EdgeKind.RABBITMQ_PUBLISHES
            )
            result.edges.append(Edge(src=owner, dst=rabbitmq_queue_id(queue), kind=kind))
        for routing in bindings:
            # Binding values are routing keys; linker can attach them to queues.
            if exchange:
                result.edges.append(
                    Edge(
                        src=owner,
                        dst=rabbitmq_exchange_id(exchange),
                        kind=EdgeKind.RABBITMQ_PUBLISHES,
                        extra={"routing_key": routing, "framework": "micronaut"},
                    )
                )


def _extract_smallrye_messaging(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not any(token in source for token in ("@Incoming", "@Outgoing", "@Channel")):
        return
    owner = file_id(ctx.repo, ctx.relative_path)
    config = load_messaging_config(ctx.repo_root)
    for match in INCOMING.finditer(source):
        _emit_channel(
            result, owner, match.group("channel"), "consume", config, line_of(source, match.start())
        )
    for match in OUTGOING.finditer(source):
        _emit_channel(
            result, owner, match.group("channel"), "produce", config, line_of(source, match.start())
        )
    if EMITTER_SEND.search(source) or "@Channel" in source:
        for match in CHANNEL.finditer(source):
            role = "produce" if EMITTER_SEND.search(source) or "Emitter" in source else "consume"
            _emit_channel(
                result,
                owner,
                match.group("channel"),
                role,
                config,
                line_of(source, match.start()),
            )


def _emit_channel(
    result: Extraction,
    owner: str,
    channel: str,
    role: str,
    config: dict,
    line: int,
) -> None:
    binding = resolve_channel(channel, config)
    extra = {
        "line": line,
        "channel": channel,
        "framework": "smallrye",
        "broker": binding.broker,
    }
    if binding.broker == "rabbitmq":
        node = Node(
            id=rabbitmq_queue_id(binding.destination),
            kind=NodeKind.RABBITMQ_QUEUE,
            name=binding.destination,
            qualified_name=binding.destination,
            extra={"queue": binding.destination, "channel": channel},
        )
        result.nodes.append(node)
        kind = EdgeKind.RABBITMQ_PUBLISHES if role == "produce" else EdgeKind.RABBITMQ_CONSUMES
        result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=extra))
        return
    _add_kafka(result, owner, binding.destination, role, line, extra=extra)


def _add_kafka(
    result: Extraction,
    owner: str,
    topic: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    node = Node(
        id=kafka_topic_id(topic),
        kind=NodeKind.KAFKA_TOPIC,
        name=topic,
        qualified_name=topic,
        extra={"topic": topic},
    )
    result.nodes.append(node)
    kind = EdgeKind.KAFKA_PRODUCES if role == "produce" else EdgeKind.KAFKA_CONSUMES
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))
