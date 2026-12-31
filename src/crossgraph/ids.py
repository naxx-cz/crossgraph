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
    digest = hashlib.sha1(
        f"{repo}:{path}:{line}:{method}:{target}".encode(),
        usedforsecurity=False,
    ).hexdigest()[:12]
    return f"http_client_call:{slug(repo)}:{digest}"


def db_table_id(table: str) -> str:
    return f"db_table:{normalize_table_name(table)}"


def scheduled_job_id(repo: str, name: str) -> str:
    return f"scheduled_job:{slug(repo)}:{slug(name)}"


def kafka_topic_id(topic: str) -> str:
    return f"kafka_topic:{topic}"


def jms_destination_id(destination: str) -> str:
    return f"jms_destination:{destination}"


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


def grpc_service_key(service: str, package: str | None = None) -> str:
    service = service.strip()
    package = (package or "").strip()
    if package:
        return f"{package}.{service}"
    return service


def grpc_method_key(service: str, method: str, package: str | None = None) -> str:
    return f"{grpc_service_key(service, package)}/{method.strip()}"


def grpc_service_id(service: str, package: str | None = None) -> str:
    return f"grpc_service:{grpc_service_key(service, package)}"


def grpc_method_id(service: str, method: str, package: str | None = None) -> str:
    return f"grpc_method:{grpc_method_key(service, method, package)}"


def graphql_operation_id(operation_type: str, field_name: str) -> str:
    kind = operation_type.strip().capitalize()
    if kind.lower() == "query":
        kind = "Query"
    elif kind.lower() == "mutation":
        kind = "Mutation"
    elif kind.lower() == "subscription":
        kind = "Subscription"
    return f"graphql_operation:{kind}.{field_name.strip()}"


def bpmn_process_id(process_id: str) -> str:
    return f"bpmn_process:{process_id.strip()}"


def bpmn_task_topic_id(topic: str) -> str:
    return f"bpmn_task_topic:{topic.strip()}"


def bpmn_message_id(name: str) -> str:
    return f"bpmn_message:{name.strip()}"


def dmn_decision_id(decision_id: str) -> str:
    return f"dmn_decision:{decision_id.strip()}"


def artifact_id(coordinate: str) -> str:
    return f"artifact:{coordinate.strip()}"


def scip_symbol_id(canonical_symbol: str) -> str:
    canonical = canonical_symbol.strip()
    raw = f"scip_symbol:{canonical}"
    if len(raw) <= 512:
        return raw
    digest = hashlib.sha1(canonical.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]
    return f"scip_symbol:{digest}:{canonical[:480]}"


def soap_operation_key(
    *,
    service: str | None = None,
    operation: str | None = None,
    namespace: str | None = None,
    local_part: str | None = None,
) -> str:
    service_name = _soap_token(service)
    operation_name = _soap_token(operation)
    ns = (namespace or "").strip().rstrip("/")
    local = _soap_token(local_part)
    if service_name and operation_name:
        return f"{service_name}/{operation_name}"
    if ns and local:
        return f"{{{ns}}}{local}"
    if local:
        return local
    return operation_name


def soap_operation_id(
    *,
    service: str | None = None,
    operation: str | None = None,
    namespace: str | None = None,
    local_part: str | None = None,
    key: str | None = None,
) -> str:
    value = (key or "").strip() or soap_operation_key(
        service=service,
        operation=operation,
        namespace=namespace,
        local_part=local_part,
    )
    return f"soap_operation:{value}"


def xsd_schema_key(namespace: str, type_name: str) -> str:
    return f"xsd:{(namespace or '').strip()}:{type_name.strip()}"


def avro_schema_key(namespace: str, name: str) -> str:
    ns = (namespace or "").strip()
    record = name.strip()
    if ns and record.startswith(f"{ns}."):
        return f"avro:{record}"
    if ns:
        return f"avro:{ns}.{record}"
    return f"avro:{record}"


def jsonschema_key(id_or_title: str) -> str:
    return f"jsonschema:{id_or_title.strip()}"


def schema_type_id(key: str) -> str:
    return f"schema_type:{key.strip()}"


def _soap_token(value: str | None) -> str:
    token = (value or "").strip().strip("\"'")
    if ":" in token and not token.startswith("{"):
        token = token.split(":")[-1]
    return token


def k8s_service_id(name: str) -> str:
    return f"k8s_service:{normalize_service_name(name)}"


def infra_service_id(name: str) -> str:
    return f"infra_service:{normalize_service_name(name)}"


def normalize_service_name(name: str) -> str:
    cleaned = name.strip().strip("'\"").lower().replace("_", "-")
    if "://" in cleaned:
        cleaned = cleaned.split("://", 1)[1]
    cleaned = cleaned.split("/", 1)[0]
    cleaned = cleaned.split(":", 1)[0]
    if ".svc" in cleaned:
        cleaned = cleaned.split(".svc", 1)[0].split(".")[0]
    return slug(cleaned) or "unnamed"


def redis_key_id(key: str) -> str:
    return f"redis_key:{key.strip()}"


def mongo_collection_id(collection: str) -> str:
    return f"mongo_collection:{collection.strip()}"


def elasticsearch_index_id(index: str) -> str:
    return f"elasticsearch_index:{index.strip()}"


def s3_bucket_id(bucket: str) -> str:
    return f"s3_bucket:{bucket.strip()}"


def normalize_table_name(table: str) -> str:
    cleaned = table.strip().strip('`"[]')
    cleaned = cleaned.replace('"', "").replace("`", "").replace("[", "").replace("]", "")
    parts = [part for part in cleaned.split(".") if part]
    if not parts:
        return "unknown"
    # Keep schema.table when present; compare case-insensitively.
    return ".".join(part.lower() for part in parts[-2:])
