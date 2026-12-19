"""Stable node identifiers used across extractors and the linker."""

from __future__ import annotations

import hashlib
import re


def slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.:/-]+", "_", value).strip("_") or "unnamed"


def repo_id(name: str) -> str:
    return f"repo:{slug(name)}"


def file_id(repo: str, path: str) -> str:
    return f"file:{slug(repo)}:{path.replace('\\', '/')}"


def symbol_id(repo: str, path: str, qualified_name: str, symbol_kind: str) -> str:
    return f"symbol:{slug(repo)}:{path.replace('\\', '/')}:{qualified_name}:{symbol_kind}"


def http_endpoint_id(repo: str, method: str, normalized_path: str) -> str:
    return f"http_endpoint:{slug(repo)}:{method.upper()}:{normalized_path}"


def http_client_call_id(repo: str, path: str, line: int, method: str, target: str) -> str:
    digest = hashlib.sha1(f"{repo}:{path}:{line}:{method}:{target}".encode()).hexdigest()[:12]
    return f"http_client_call:{slug(repo)}:{digest}"


def db_table_id(table: str) -> str:
    return f"db_table:{normalize_table_name(table)}"


def kafka_topic_id(topic: str) -> str:
    return f"kafka_topic:{topic}"


def rabbitmq_queue_id(queue: str) -> str:
    return f"rabbitmq_queue:{queue}"


def rabbitmq_exchange_id(exchange: str) -> str:
    return f"rabbitmq_exchange:{exchange}"


def nats_subject_id(subject: str) -> str:
    return f"nats_subject:{subject}"


def sqs_queue_id(queue: str) -> str:
    return f"sqs_queue:{queue}"


def sns_topic_id(topic: str) -> str:
    return f"sns_topic:{topic}"


def normalize_table_name(table: str) -> str:
    cleaned = table.strip().strip('`"[]')
    cleaned = cleaned.replace('"', "").replace("`", "").replace("[", "").replace("]", "")
    parts = [part for part in cleaned.split(".") if part]
    if not parts:
        return "unknown"
    # Keep schema.table when present; compare case-insensitively.
    return ".".join(part.lower() for part in parts[-2:])
