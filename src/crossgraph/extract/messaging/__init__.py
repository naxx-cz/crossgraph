"""Kafka, RabbitMQ, and deep messaging extractors."""

from crossgraph.extract.messaging.core import extract_messaging
from crossgraph.extract.messaging.deep import extract_deep_messaging

__all__ = ["extract_deep_messaging", "extract_messaging"]
