"""Native and polyglot Kafka client extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import add_kafka, line_of, quoted_strings
from crossgraph.ids import file_id

JAVA_PRODUCER_RECORD = re.compile(
    r"""new\s+ProducerRecord(?:\s*<[^>]*>)?\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
JAVA_SUBSCRIBE = re.compile(
    r"""\.subscribe\s*\(\s*(?:List\.of|Set\.of|Arrays\.asList|Collections\.singleton(?:List)?)\s*\((?P<args>[^)]*)\)""",
)
JAVA_SUBSCRIBE_LITERAL = re.compile(
    r"""(?:KafkaConsumer|consumer)\s*(?:<[^>]*>)?[^;\n]{0,40}\.subscribe\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
PY_CONFLUENT_PRODUCE = re.compile(
    r"""\.produce\s*\(\s*(?:topic\s*=\s*)?[\"'](?P<topic>[^\"']+)[\"']""",
)
PY_SEND = re.compile(
    r"""\.(?:send|send_and_wait)\s*\(\s*(?:topic\s*=\s*)?[\"'](?P<topic>[^\"']+)[\"']""",
)
PY_CONSUMER_CTOR = re.compile(
    r"""(?:AIOKafkaConsumer|KafkaConsumer)\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
PY_SUBSCRIBE = re.compile(
    r"""\.subscribe\s*\(\s*(?:topics\s*=\s*)?\[(?P<args>[^\]]*)\]""",
)
GO_WRITER = re.compile(
    r"""(?:kafka\.)?Writer\s*\{(?P<body>[^}]*)\}""",
    re.DOTALL,
)
GO_READER = re.compile(
    r"""(?:kafka\.)?(?:NewReader\s*\(\s*)?(?:kafka\.)?ReaderConfig\s*\{(?P<body>[^}]*)\}""",
    re.DOTALL,
)
GO_TOPIC_FIELD = re.compile(r"""Topic\s*:\s*[\"'](?P<topic>[^\"']+)[\"']""")
SARAMA_PRODUCER = re.compile(
    r"""ProducerMessage\s*\{(?P<body>[^}]*)\}""",
    re.DOTALL,
)
SARAMA_CONSUME_PARTITION = re.compile(
    r"""ConsumePartition\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
SARAMA_CONSUME = re.compile(
    r"""\.Consume\s*\(\s*[^,]+,\s*\[\]string\{(?P<args>[^}]*)\}""",
)
JS_SEND = re.compile(
    r"""\.send\s*\(\s*\{(?P<body>[^}]*)\}""",
    re.DOTALL,
)
JS_SUBSCRIBE = re.compile(
    r"""\.subscribe\s*\(\s*\{(?P<body>[^}]*)\}""",
    re.DOTALL,
)
JS_TOPIC_FIELD = re.compile(r"""topics?\s*:\s*(?:\[(?P<list>[^\]]*)\]|[\"'`](?P<topic>[^\"'`]+)[\"'`])""")

KAFKA_HINT = re.compile(
    r"""kafka|Kafka|kafkajs|aiokafka|confluent_kafka|sarama|ProducerRecord|KafkaProducer|KafkaConsumer""",
)


def extract_kafka_clients(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if ctx.language not in {"java", "kotlin", "python", "go", "javascript", "typescript", "tsx"}:
        return result
    if not KAFKA_HINT.search(source):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    language = ctx.language
    if language in {"java", "kotlin"}:
        _extract_java(source, owner, result)
    elif language == "python":
        _extract_python(source, owner, result)
    elif language == "go":
        _extract_go(source, owner, result)
    else:
        _extract_js(source, owner, result)
    return result


def _extract_java(source: str, owner: str, result: Extraction) -> None:
    extra = {"client": "kafka-java"}
    for match in JAVA_PRODUCER_RECORD.finditer(source):
        add_kafka(result, owner, match.group("topic"), "produce", line_of(source, match.start()), extra)
    for match in JAVA_SUBSCRIBE.finditer(source):
        line = line_of(source, match.start())
        for topic in quoted_strings(match.group("args")):
            add_kafka(result, owner, topic, "consume", line, extra)
    for match in JAVA_SUBSCRIBE_LITERAL.finditer(source):
        add_kafka(result, owner, match.group("topic"), "consume", line_of(source, match.start()), extra)


def _extract_python(source: str, owner: str, result: Extraction) -> None:
    extra = {"client": "kafka-python"}
    for pattern, role in (
        (PY_CONFLUENT_PRODUCE, "produce"),
        (PY_SEND, "produce"),
        (PY_CONSUMER_CTOR, "consume"),
    ):
        for match in pattern.finditer(source):
            add_kafka(
                result,
                owner,
                match.group("topic"),
                role,
                line_of(source, match.start()),
                extra,
            )
    for match in PY_SUBSCRIBE.finditer(source):
        line = line_of(source, match.start())
        for topic in quoted_strings(match.group("args")):
            add_kafka(result, owner, topic, "consume", line, extra)


def _extract_go(source: str, owner: str, result: Extraction) -> None:
    extra = {"client": "kafka-go"}
    for match in GO_WRITER.finditer(source):
        topic_match = GO_TOPIC_FIELD.search(match.group("body"))
        if topic_match:
            add_kafka(
                result,
                owner,
                topic_match.group("topic"),
                "produce",
                line_of(source, match.start()),
                extra,
            )
    for match in GO_READER.finditer(source):
        topic_match = GO_TOPIC_FIELD.search(match.group("body"))
        if topic_match:
            add_kafka(
                result,
                owner,
                topic_match.group("topic"),
                "consume",
                line_of(source, match.start()),
                extra,
            )
    extra_sarama = {"client": "sarama"}
    for match in SARAMA_PRODUCER.finditer(source):
        topic_match = GO_TOPIC_FIELD.search(match.group("body"))
        if topic_match:
            add_kafka(
                result,
                owner,
                topic_match.group("topic"),
                "produce",
                line_of(source, match.start()),
                extra_sarama,
            )
    for match in SARAMA_CONSUME_PARTITION.finditer(source):
        add_kafka(
            result,
            owner,
            match.group("topic"),
            "consume",
            line_of(source, match.start()),
            extra_sarama,
        )
    for match in SARAMA_CONSUME.finditer(source):
        line = line_of(source, match.start())
        for topic in quoted_strings(match.group("args")):
            add_kafka(result, owner, topic, "consume", line, extra_sarama)


def _extract_js(source: str, owner: str, result: Extraction) -> None:
    extra = {"client": "kafkajs"}
    for match in JS_SEND.finditer(source):
        line = line_of(source, match.start())
        for topic in _js_topics(match.group("body")):
            add_kafka(result, owner, topic, "produce", line, extra)
    for match in JS_SUBSCRIBE.finditer(source):
        line = line_of(source, match.start())
        for topic in _js_topics(match.group("body")):
            add_kafka(result, owner, topic, "consume", line, extra)


def _js_topics(body: str) -> list[str]:
    topics: list[str] = []
    for match in JS_TOPIC_FIELD.finditer(body):
        if match.group("topic"):
            topics.append(match.group("topic"))
        elif match.group("list"):
            topics.extend(quoted_strings(match.group("list")))
    return topics
