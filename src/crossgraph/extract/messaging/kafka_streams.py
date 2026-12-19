"""Kafka Streams topology topic extraction for Java and Kotlin."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import add_kafka, line_of, quoted_strings
from crossgraph.ids import file_id

STREAM_CALL = re.compile(
    r"""\.(?P<op>stream|table|globalTable)\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
SINK_CALL = re.compile(
    r"""\.(?P<op>to|through)\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
CONSUMED_TOPIC = re.compile(
    r"""Consumed\s*\.\s*(?:with|as)\s*\([^)]*?[\"'](?P<topic>[^\"']+)[\"']""",
)
PRODUCED_TOPIC = re.compile(
    r"""Produced\s*\.\s*(?:with|as|stream)\s*\([^)]*?[\"'](?P<topic>[^\"']+)[\"']""",
)
KSTREAM_TOPIC = re.compile(
    r"""(?:KStream|KTable|GlobalKTable|Consumed|Produced)\b[^;\n]{0,80}[\"'](?P<topic>[^\"']+)[\"']""",
)
STREAMS_HINT = re.compile(
    r"""StreamsBuilder|KafkaStreams|KStream|KTable|GlobalKTable|Consumed\.|Produced\.""",
)


def extract_kafka_streams(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in {"java", "kotlin"}:
        return result
    source = ctx.source
    if not STREAMS_HINT.search(source):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    extra = {"framework": "kafka-streams"}
    for match in STREAM_CALL.finditer(source):
        add_kafka(
            result,
            owner,
            match.group("topic"),
            "consume",
            line_of(source, match.start()),
            extra={**extra, "op": match.group("op")},
        )
    for match in SINK_CALL.finditer(source):
        line = line_of(source, match.start())
        add_kafka(
            result,
            owner,
            match.group("topic"),
            "produce",
            line,
            extra={**extra, "op": match.group("op")},
        )
        if match.group("op") == "through":
            add_kafka(
                result,
                owner,
                match.group("topic"),
                "consume",
                line,
                extra={**extra, "op": "through"},
            )
    for match in CONSUMED_TOPIC.finditer(source):
        add_kafka(
            result,
            owner,
            match.group("topic"),
            "consume",
            line_of(source, match.start()),
            extra={**extra, "op": "Consumed"},
        )
    for match in PRODUCED_TOPIC.finditer(source):
        add_kafka(
            result,
            owner,
            match.group("topic"),
            "produce",
            line_of(source, match.start()),
            extra={**extra, "op": "Produced"},
        )
    # Topic literals that appear next to KStream / Produced / Consumed bindings.
    for match in KSTREAM_TOPIC.finditer(source):
        window = match.group(0)
        topics = quoted_strings(window) or [match.group("topic")]
        role = "produce" if "Produced" in window or ".to(" in window else "consume"
        for topic in topics:
            add_kafka(
                result,
                owner,
                topic,
                role,
                line_of(source, match.start()),
                extra={**extra, "op": "binding"},
            )
    return result
