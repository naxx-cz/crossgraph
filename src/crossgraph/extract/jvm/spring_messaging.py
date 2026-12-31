"""Spring Kafka, JMS, and RabbitMQ producer/consumer extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.jvm.config import load_application_properties, resolve_placeholders
from crossgraph.extract.jvm.spring import parse_annotation_args
from crossgraph.extract.messaging.emit import (
    add_jms,
    add_kafka,
    add_rabbit_exchange,
    add_rabbit_queue,
    line_of,
)
from crossgraph.ids import file_id

SPRING_MESSAGING_HINTS = (
    "org.springframework.kafka",
    "org.springframework.jms",
    "org.springframework.amqp",
    "KafkaTemplate",
    "JmsTemplate",
    "JmsListener",
    "RabbitTemplate",
    "QueueBinding",
    "@KafkaListener",
    "@RabbitListener",
)
STRING_CONST = re.compile(
    r"""(?:(?:public|protected|private|static|final|const)\s+)*"""
    r"""(?:String|val|var)\s+([A-Za-z_][\w]*)\s*=\s*("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
)
KAFKA_SEND = re.compile(
    r"""(?:kafkaTemplate|KafkaTemplate|\w+KafkaTemplate)\s*\.\s*(?P<op>send|sendDefault)\s*\(\s*(?P<arg>[^,)]+)""",
)
JMS_SEND = re.compile(
    r"""(?:jmsTemplate|JmsTemplate|\w+JmsTemplate)\s*\.\s*(?:convertAndSend|send)\s*\(\s*(?P<arg>[^,)]+)""",
)
RABBIT_SEND = re.compile(
    r"""(?:rabbitTemplate|RabbitTemplate|\w+RabbitTemplate)\s*\.\s*(?:convertAndSend|send)\s*\((?P<args>[^;]*)\)""",
)
QUEUE_CTOR = re.compile(
    r"""(?:new\s+)?(?:Queue|QueueBuilder\.(?:durable|nonDurable|nonDurableExclusive))\s*\(\s*(?P<arg>[^)]+)\)"""
)
EXCHANGE_CTOR = re.compile(
    r"""(?:new\s+)?(?:DirectExchange|TopicExchange|FanoutExchange|HeadersExchange|CustomExchange|ExchangeBuilder\.\w+Exchange)\s*\(\s*(?P<arg>[^),]+)"""
)
BINDING_BUILDER = re.compile(r"""BindingBuilder\s*\.\s*bind\s*\(""")
BEAN_METHOD = re.compile(
    r"""(?:@Bean\b[\s\S]{0,160}?)?(?:public|protected|private)?\s*(?:Queue|DirectExchange|TopicExchange|FanoutExchange|HeadersExchange|Exchange)\s+(?P<name>[A-Za-z_][\w]*)\s*\("""
)
TOPIC_PARTITION = re.compile(r"""topic\s*=\s*[\"']([^\"']+)[\"']""")
QUEUE_BINDING_QUEUE = re.compile(
    r"""@(?:[\w.]+\.)?Queue\s*\([^)]*?(?:value\s*=\s*)?[\"']([^\"']+)[\"']"""
)
QUEUE_BINDING_EXCHANGE = re.compile(
    r"""@(?:[\w.]+\.)?Exchange\s*\([^)]*?(?:value\s*=\s*)?[\"']([^\"']+)[\"']"""
)
QUEUE_BINDING_KEY = re.compile(r"""key\s*=\s*(?:\{\s*)?[\"']([^\"']+)[\"']""")


def extract_spring_messaging(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in {"java", "kotlin"}:
        return result
    source = ctx.source
    if not _looks_like_spring_messaging(source):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    properties = load_application_properties(ctx.repo_root)
    constants = _constants(source)
    _extract_kafka(source, owner, properties, constants, result)
    _extract_jms(source, owner, properties, constants, result)
    _extract_rabbit(source, owner, properties, constants, result)
    return result


def _looks_like_spring_messaging(source: str) -> bool:
    if "io.micronaut" in source:
        return False
    return any(hint in source for hint in SPRING_MESSAGING_HINTS)


def _constants(source: str) -> dict[str, str]:
    constants: dict[str, str] = {}
    for match in STRING_CONST.finditer(source):
        constants[match.group(1)] = _unquote(match.group(2))
    return constants


def _unquote(text: str) -> str:
    value = text.strip()
    if len(value) >= 2 and value[0] in {'"', "'"} and value[-1] == value[0]:
        return value[1:-1].replace("\\$", "$")
    return value


def _resolve(value: str, properties: dict[str, str], constants: dict[str, str]) -> str:
    text = value.strip()
    if text in constants:
        text = constants[text]
    elif "." in text and text.split(".")[-1] in constants:
        text = constants[text.split(".")[-1]]
    quoted = _unquote(text) if text[:1] in {'"', "'"} else text
    return resolve_placeholders(quoted, properties)


def _eval_arg(expr: str, properties: dict[str, str], constants: dict[str, str]) -> str:
    value = expr.strip().rstrip(",")
    if not value or value in {"null", "true", "false"}:
        return ""
    if value[:1] in {'"', "'"}:
        return _resolve(value, properties, constants)
    if re.fullmatch(r"[A-Za-z_][\w.]*", value):
        resolved = _resolve(value, properties, constants)
        return resolved if resolved != value or value in constants else ""
    return ""


def _annotation_spans(source: str, name: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    needle = f"@{name}"
    start = 0
    while True:
        index = source.find(needle, start)
        if index < 0:
            break
        cursor = index + len(needle)
        while cursor < len(source) and source[cursor].isspace():
            cursor += 1
        args = ""
        end = cursor
        if cursor < len(source) and source[cursor] == "(":
            close = _matching_paren(source, cursor)
            if close < 0:
                start = index + 1
                continue
            args = source[cursor + 1 : close]
            end = close + 1
        found.append((args, index))
        start = end
    return found


def _matching_paren(source: str, open_index: int) -> int:
    depth = 0
    in_string: str | None = None
    escape = False
    for index in range(open_index, len(source)):
        char = source[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == in_string:
                in_string = None
            continue
        if char in {'"', "'"}:
            in_string = char
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _string_values(raw: str | list[str] | None) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [item for item in raw if item]
    return [raw] if raw else []


def _extract_kafka(
    source: str,
    owner: str,
    properties: dict[str, str],
    constants: dict[str, str],
    result: Extraction,
) -> None:
    for args, start in _annotation_spans(source, "KafkaListener"):
        parsed = parse_annotation_args(args, constants)
        line = line_of(source, start)
        topics = [
            _resolve(item, properties, constants)
            for item in _string_values(parsed.named.get("topics") or parsed.positional[:1] or None)
        ]
        if not topics and parsed.positional:
            topics = [
                _resolve(item, properties, constants)
                for item in _string_values(parsed.positional[0])
            ]
        for topic in topics:
            if topic:
                add_kafka(
                    result, owner, topic, "consume", line, extra={"framework": "spring-kafka"}
                )
        patterns = [
            _resolve(item, properties, constants)
            for item in _string_values(parsed.named.get("topicPattern"))
        ]
        if not patterns:
            patterns = [
                _resolve(match, properties, constants)
                for match in TOPIC_PARTITION.findall(args)
                if "topicPattern" in args
            ]
        for pattern in patterns:
            if pattern:
                add_kafka(
                    result,
                    owner,
                    pattern,
                    "consume",
                    line,
                    extra={"framework": "spring-kafka", "pattern": True},
                )
        if "topicPartitions" in args:
            for topic in TOPIC_PARTITION.findall(args):
                resolved = _resolve(topic, properties, constants)
                if resolved:
                    add_kafka(
                        result,
                        owner,
                        resolved,
                        "consume",
                        line,
                        extra={"framework": "spring-kafka"},
                    )
    default_topic = properties.get("spring.kafka.template.default-topic") or properties.get(
        "spring.kafka.template.defaultTopic", ""
    )
    for match in KAFKA_SEND.finditer(source):
        line = line_of(source, match.start())
        if match.group("op") == "sendDefault":
            topic = _resolve(default_topic, properties, constants) if default_topic else ""
        else:
            topic = _eval_arg(match.group("arg"), properties, constants)
        if topic:
            add_kafka(result, owner, topic, "produce", line, extra={"framework": "spring-kafka"})


def _extract_jms(
    source: str,
    owner: str,
    properties: dict[str, str],
    constants: dict[str, str],
    result: Extraction,
) -> None:
    for args, start in _annotation_spans(source, "JmsListener"):
        parsed = parse_annotation_args(args, constants)
        destinations = _string_values(
            parsed.named.get("destination") or (parsed.positional[0] if parsed.positional else None)
        )
        line = line_of(source, start)
        for destination in destinations:
            resolved = _resolve(destination, properties, constants)
            if resolved:
                add_jms(result, owner, resolved, "consume", line, extra={"framework": "spring-jms"})
    default_destination = properties.get(
        "spring.jms.template.default-destination"
    ) or properties.get("spring.jms.template.defaultDestination", "")
    for match in JMS_SEND.finditer(source):
        destination = _eval_arg(match.group("arg"), properties, constants)
        if not destination and default_destination:
            destination = _resolve(default_destination, properties, constants)
        if destination:
            add_jms(
                result,
                owner,
                destination,
                "produce",
                line_of(source, match.start()),
                extra={"framework": "spring-jms"},
            )


def _extract_rabbit(
    source: str,
    owner: str,
    properties: dict[str, str],
    constants: dict[str, str],
    result: Extraction,
) -> None:
    beans = _rabbit_beans(source, properties, constants)
    for args, start in _annotation_spans(source, "RabbitListener"):
        parsed = parse_annotation_args(args, constants)
        line = line_of(source, start)
        queues = [
            _resolve(item, properties, constants)
            for item in _string_values(
                parsed.named.get("queues") or (parsed.positional[0] if parsed.positional else None)
            )
        ]
        for queue in queues:
            if queue:
                add_rabbit_queue(
                    result, owner, queue, "consume", line, extra={"framework": "spring-rabbit"}
                )
        if "bindings" in args or "@QueueBinding" in args:
            binding_queues = [
                _resolve(item, properties, constants) for item in QUEUE_BINDING_QUEUE.findall(args)
            ]
            exchanges = [
                _resolve(item, properties, constants)
                for item in QUEUE_BINDING_EXCHANGE.findall(args)
            ]
            keys = [
                _resolve(item, properties, constants) for item in QUEUE_BINDING_KEY.findall(args)
            ]
            routing = keys[0] if keys else ""
            exchange = exchanges[0] if exchanges else ""
            for queue in binding_queues:
                extra = {"framework": "spring-rabbit"}
                if exchange:
                    extra["exchange"] = exchange
                if routing:
                    extra["routing_key"] = routing
                add_rabbit_queue(result, owner, queue, "consume", line, extra=extra)
            if exchange:
                add_rabbit_exchange(
                    result,
                    owner,
                    exchange,
                    None,
                    line,
                    extra={"framework": "spring-rabbit", "routing_key": routing},
                )
    for match in QUEUE_CTOR.finditer(source):
        queue = _eval_arg(match.group("arg").split(",")[0], properties, constants)
        if queue:
            add_rabbit_queue(
                result,
                owner,
                queue,
                None,
                line_of(source, match.start()),
                extra={"framework": "spring-rabbit"},
            )
    for match in EXCHANGE_CTOR.finditer(source):
        exchange = _eval_arg(match.group("arg"), properties, constants)
        if exchange:
            add_rabbit_exchange(
                result,
                owner,
                exchange,
                None,
                line_of(source, match.start()),
                extra={"framework": "spring-rabbit"},
            )
    for match in BINDING_BUILDER.finditer(source):
        queue_expr, after_queue = _call_arg(source, match.end() - 1)
        to_match = re.search(r"""\.\s*to\s*\(""", source[after_queue : after_queue + 80])
        exchange_expr = ""
        routing = ""
        if to_match:
            exchange_expr, after_exchange = _call_arg(source, after_queue + to_match.end() - 1)
            with_match = re.search(
                r"""\.\s*with\s*\(""", source[after_exchange : after_exchange + 80]
            )
            if with_match:
                key_expr, _after_key = _call_arg(source, after_exchange + with_match.end() - 1)
                routing = _eval_arg(key_expr, properties, constants)
        queue = _resolve_bean_or_value(queue_expr, beans, properties, constants)
        exchange = _resolve_bean_or_value(exchange_expr, beans, properties, constants)
        line = line_of(source, match.start())
        if queue:
            extra = {"framework": "spring-rabbit"}
            if exchange:
                extra["exchange"] = exchange
            if routing:
                extra["routing_key"] = routing
            add_rabbit_queue(result, owner, queue, None, line, extra=extra)
        if exchange:
            add_rabbit_exchange(
                result,
                owner,
                exchange,
                None,
                line,
                extra={"framework": "spring-rabbit", "routing_key": routing},
            )
    for match in RABBIT_SEND.finditer(source):
        args = _split_args(match.group("args"))
        values = [_eval_arg(item, properties, constants) for item in args]
        values = [item for item in values if item]
        line = line_of(source, match.start())
        if len(values) >= 2:
            exchange, routing = values[0], values[1]
            add_rabbit_exchange(
                result,
                owner,
                exchange,
                "produce",
                line,
                extra={"framework": "spring-rabbit", "routing_key": routing},
            )
        elif len(values) == 1:
            add_rabbit_queue(
                result,
                owner,
                values[0],
                "produce",
                line,
                extra={"framework": "spring-rabbit", "routing_key": values[0]},
            )


def _rabbit_beans(
    source: str,
    properties: dict[str, str],
    constants: dict[str, str],
) -> dict[str, str]:
    beans: dict[str, str] = {}
    for match in BEAN_METHOD.finditer(source):
        name = match.group("name")
        window = source[match.end() : match.end() + 240]
        queue = QUEUE_CTOR.search(window)
        exchange = EXCHANGE_CTOR.search(window)
        if queue:
            value = _eval_arg(queue.group("arg").split(",")[0], properties, constants)
            if value:
                beans[name] = value
        elif exchange:
            value = _eval_arg(exchange.group("arg"), properties, constants)
            if value:
                beans[name] = value
    return beans


def _resolve_bean_or_value(
    expr: str,
    beans: dict[str, str],
    properties: dict[str, str],
    constants: dict[str, str],
) -> str:
    value = expr.strip()
    direct = _eval_arg(value, properties, constants)
    if direct:
        return direct
    call = re.match(r"([A-Za-z_][\w]*)\s*\(", value)
    if call and call.group(1) in beans:
        return beans[call.group(1)]
    if value in beans:
        return beans[value]
    return ""


def _call_arg(source: str, open_index: int) -> tuple[str, int]:
    close = _matching_paren(source, open_index)
    if close < 0:
        return "", open_index
    return source[open_index + 1 : close].strip(), close + 1


def _split_args(args: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    in_string: str | None = None
    escape = False
    for char in args:
        if in_string:
            current.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == in_string:
                in_string = None
            continue
        if char in {'"', "'"}:
            in_string = char
            current.append(char)
            continue
        if char in "({[":
            depth += 1
        elif char in ")}]":
            depth = max(0, depth - 1)
        if char == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    if current:
        parts.append("".join(current).strip())
    return parts
