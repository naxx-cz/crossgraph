"""Polyglot RabbitMQ client extraction for Python, JS/TS, and Go."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import add_rabbit_exchange, add_rabbit_queue, line_of
from crossgraph.ids import file_id

PY_PUBLISH_KW = re.compile(
    r"""basic_publish\s*\((?P<args>[^)]*)\)""",
)
PY_CONSUME = re.compile(
    r"""basic_consume\s*\(\s*(?:queue\s*=\s*)?[\"'](?P<queue>[^\"']+)[\"']""",
)
PY_QUEUE_DECLARE = re.compile(
    r"""(?:queue_declare|declare_queue)\s*\(\s*(?:queue\s*=\s*)?[\"'](?P<queue>[^\"']+)[\"']""",
)
PY_EXCHANGE_DECLARE = re.compile(
    r"""(?:exchange_declare|declare_exchange)\s*\(\s*(?:exchange\s*=\s*)?[\"'](?P<exchange>[^\"']+)[\"']""",
)
PY_GET_EXCHANGE = re.compile(
    r"""get_exchange\s*\(\s*[\"'](?P<exchange>[^\"']+)[\"']""",
)
AIO_PUBLISH = re.compile(
    r"""\.publish\s*\([^)]*routing_key\s*=\s*[\"'](?P<routing>[^\"']+)[\"']""",
)
JS_PUBLISH = re.compile(
    r"""\.publish\s*\(\s*[\"'`](?P<exchange>[^\"'`]+)[\"'`]\s*,\s*[\"'`](?P<routing>[^\"'`]+)[\"'`]""",
)
JS_SEND_TO_QUEUE = re.compile(
    r"""sendToQueue\s*\(\s*[\"'`](?P<queue>[^\"'`]+)[\"'`]""",
)
JS_CONSUME = re.compile(
    r"""\.consume\s*\(\s*[\"'`](?P<queue>[^\"'`]+)[\"'`]""",
)
JS_ASSERT_QUEUE = re.compile(
    r"""assertQueue\s*\(\s*[\"'`](?P<queue>[^\"'`]+)[\"'`]""",
)
JS_ASSERT_EXCHANGE = re.compile(
    r"""assertExchange\s*\(\s*[\"'`](?P<exchange>[^\"'`]+)[\"'`]""",
)
GO_PUBLISH = re.compile(
    r"""Publish\s*\(\s*[\"'](?P<exchange>[^\"']*)[\"']\s*,\s*[\"'](?P<routing>[^\"']+)[\"']""",
)
GO_PUBLISH_CTX = re.compile(
    r"""PublishWithContext\s*\(\s*[^,]+,\s*[\"'](?P<exchange>[^\"']*)[\"']\s*,\s*[\"'](?P<routing>[^\"']+)[\"']""",
)
GO_CONSUME = re.compile(
    r"""\.Consume\s*\(\s*[\"'](?P<queue>[^\"']+)[\"']""",
)
GO_QUEUE_DECLARE = re.compile(
    r"""QueueDeclare\s*\(\s*[\"'](?P<queue>[^\"']+)[\"']""",
)
GO_EXCHANGE_DECLARE = re.compile(
    r"""ExchangeDeclare\s*\(\s*[\"'](?P<exchange>[^\"']+)[\"']""",
)
KW_EXCHANGE = re.compile(r"""\bexchange\s*=\s*[\"'](?P<exchange>[^\"']*)[\"']""")
KW_ROUTING = re.compile(r"""\brouting_key\s*=\s*[\"'](?P<routing>[^\"']+)[\"']""")
RABBIT_HINT = re.compile(
    r"""pika|aio_pika|aio-pika|amqplib|amqp091|streadway/amqp|basic_publish|sendToQueue|QueueDeclare|assertQueue""",
)


def extract_polyglot_rabbitmq(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in {"python", "javascript", "typescript", "tsx", "go"}:
        return result
    source = ctx.source
    if not RABBIT_HINT.search(source):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    if ctx.language == "python":
        _extract_python(source, owner, result)
    elif ctx.language == "go":
        _extract_go(source, owner, result)
    else:
        _extract_js(source, owner, result)
    return result


def _extract_python(source: str, owner: str, result: Extraction) -> None:
    extra = {"client": "pika"}
    for match in PY_QUEUE_DECLARE.finditer(source):
        add_rabbit_queue(result, owner, match.group("queue"), None, line_of(source, match.start()), extra)
    for match in PY_EXCHANGE_DECLARE.finditer(source):
        add_rabbit_exchange(
            result, owner, match.group("exchange"), None, line_of(source, match.start()), extra
        )
    for match in PY_GET_EXCHANGE.finditer(source):
        add_rabbit_exchange(
            result, owner, match.group("exchange"), None, line_of(source, match.start()), extra
        )
    for match in PY_CONSUME.finditer(source):
        add_rabbit_queue(
            result, owner, match.group("queue"), "consume", line_of(source, match.start()), extra
        )
    for match in PY_PUBLISH_KW.finditer(source):
        args = match.group("args")
        exchange_match = KW_EXCHANGE.search(args)
        routing_match = KW_ROUTING.search(args)
        exchange = exchange_match.group("exchange") if exchange_match else ""
        routing = routing_match.group("routing") if routing_match else ""
        if not exchange and not routing:
            positional = re.findall(r"""[\"']([^\"']*)[\"']""", args)
            if positional:
                exchange = positional[0]
            if len(positional) > 1:
                routing = positional[1]
        _emit_publish(result, owner, exchange, routing, line_of(source, match.start()), extra)
    if "aio_pika" in source or "aio-pika" in source or "aio_pika" in source.replace("-", "_"):
        for match in AIO_PUBLISH.finditer(source):
            routing = match.group("routing")
            _emit_publish(
                result,
                owner,
                "",
                routing,
                line_of(source, match.start()),
                {"client": "aio-pika", "routing_key": routing},
            )


def _extract_js(source: str, owner: str, result: Extraction) -> None:
    extra = {"client": "amqplib"}
    for match in JS_ASSERT_QUEUE.finditer(source):
        add_rabbit_queue(result, owner, match.group("queue"), None, line_of(source, match.start()), extra)
    for match in JS_ASSERT_EXCHANGE.finditer(source):
        add_rabbit_exchange(
            result, owner, match.group("exchange"), None, line_of(source, match.start()), extra
        )
    for match in JS_CONSUME.finditer(source):
        add_rabbit_queue(
            result, owner, match.group("queue"), "consume", line_of(source, match.start()), extra
        )
    for match in JS_SEND_TO_QUEUE.finditer(source):
        add_rabbit_queue(
            result,
            owner,
            match.group("queue"),
            "produce",
            line_of(source, match.start()),
            extra={**extra, "routing_key": match.group("queue")},
        )
    for match in JS_PUBLISH.finditer(source):
        _emit_publish(
            result,
            owner,
            match.group("exchange"),
            match.group("routing"),
            line_of(source, match.start()),
            extra,
        )


def _extract_go(source: str, owner: str, result: Extraction) -> None:
    extra = {"client": "amqp"}
    for match in GO_QUEUE_DECLARE.finditer(source):
        add_rabbit_queue(result, owner, match.group("queue"), None, line_of(source, match.start()), extra)
    for match in GO_EXCHANGE_DECLARE.finditer(source):
        add_rabbit_exchange(
            result, owner, match.group("exchange"), None, line_of(source, match.start()), extra
        )
    for match in GO_CONSUME.finditer(source):
        add_rabbit_queue(
            result, owner, match.group("queue"), "consume", line_of(source, match.start()), extra
        )
    for pattern in (GO_PUBLISH, GO_PUBLISH_CTX):
        for match in pattern.finditer(source):
            _emit_publish(
                result,
                owner,
                match.group("exchange"),
                match.group("routing"),
                line_of(source, match.start()),
                extra,
            )


def _emit_publish(
    result: Extraction,
    owner: str,
    exchange: str,
    routing: str,
    line: int,
    extra: dict,
) -> None:
    payload = {**extra, "routing_key": routing}
    if exchange:
        add_rabbit_exchange(result, owner, exchange, "produce", line, payload)
        return
    if routing:
        add_rabbit_queue(result, owner, routing, "produce", line, payload)
