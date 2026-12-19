"""Orchestrate deep messaging extractors without changing legacy Kafka/Rabbit hits."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.asyncapi import extract_asyncapi
from crossgraph.extract.messaging.aws import extract_aws_messaging
from crossgraph.extract.messaging.kafka_clients import extract_kafka_clients
from crossgraph.extract.messaging.kafka_streams import extract_kafka_streams
from crossgraph.extract.messaging.nats import extract_nats
from crossgraph.extract.messaging.rabbitmq import extract_polyglot_rabbitmq
from crossgraph.extract.messaging.spring_cloud_stream import extract_spring_cloud_stream

CONFIG_SUFFIXES = {".yml", ".yaml", ".properties", ".json"}
CODE_LANGUAGES = {"java", "kotlin", "python", "go", "javascript", "typescript", "tsx", "csharp"}


def extract_deep_messaging(ctx: FileContext) -> Extraction:
    result = Extraction()
    suffix = ctx.path.suffix.lower()
    if suffix in CONFIG_SUFFIXES or ctx.path.name.lower().startswith("asyncapi"):
        result.extend(extract_spring_cloud_stream(ctx))
        result.extend(extract_asyncapi(ctx))
        return result
    if ctx.language not in CODE_LANGUAGES:
        return result
    result.extend(extract_kafka_streams(ctx))
    result.extend(extract_spring_cloud_stream(ctx))
    result.extend(extract_kafka_clients(ctx))
    result.extend(extract_polyglot_rabbitmq(ctx))
    result.extend(extract_nats(ctx))
    result.extend(extract_aws_messaging(ctx))
    return result
