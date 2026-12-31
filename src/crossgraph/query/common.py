"""Shared helpers for CrossGraph query and analysis tools."""

from __future__ import annotations

from typing import Any

from crossgraph.models import SHARED_BOUNDARY_KINDS, Edge, Node, NodeKind
from crossgraph.store import GraphStore

BOUNDARY_NODE_KINDS = {
    NodeKind.HTTP_ENDPOINT,
    NodeKind.HTTP_CLIENT_CALL,
    NodeKind.DB_TABLE,
    NodeKind.SCHEDULED_JOB,
    NodeKind.KAFKA_TOPIC,
    NodeKind.JMS_DESTINATION,
    NodeKind.RABBITMQ_QUEUE,
    NodeKind.RABBITMQ_EXCHANGE,
    NodeKind.NATS_SUBJECT,
    NodeKind.SQS_QUEUE,
    NodeKind.SNS_TOPIC,
    NodeKind.GRPC_SERVICE,
    NodeKind.GRPC_METHOD,
    NodeKind.GRAPHQL_OPERATION,
    NodeKind.K8S_SERVICE,
    NodeKind.INFRA_SERVICE,
    NodeKind.BPMN_PROCESS,
    NodeKind.BPMN_TASK_TOPIC,
    NodeKind.BPMN_MESSAGE,
    NodeKind.DMN_DECISION,
    NodeKind.ARTIFACT,
    NodeKind.SOAP_OPERATION,
    NodeKind.SCHEMA_TYPE,
    NodeKind.REDIS_KEY,
    NodeKind.MONGO_COLLECTION,
    NodeKind.ELASTICSEARCH_INDEX,
    NodeKind.S3_BUCKET,
    NodeKind.SCIP_SYMBOL,
}

HIGH_RISK_KINDS = {
    NodeKind.DB_TABLE,
    NodeKind.SCHEDULED_JOB,
    NodeKind.KAFKA_TOPIC,
    NodeKind.JMS_DESTINATION,
    NodeKind.RABBITMQ_QUEUE,
    NodeKind.RABBITMQ_EXCHANGE,
    NodeKind.NATS_SUBJECT,
    NodeKind.SQS_QUEUE,
    NodeKind.SNS_TOPIC,
    NodeKind.BPMN_PROCESS,
    NodeKind.BPMN_TASK_TOPIC,
    NodeKind.BPMN_MESSAGE,
    NodeKind.DMN_DECISION,
    NodeKind.ARTIFACT,
    NodeKind.SCHEMA_TYPE,
    NodeKind.SOAP_OPERATION,
    NodeKind.SCIP_SYMBOL,
}

MEDIUM_RISK_KINDS = {
    NodeKind.HTTP_ENDPOINT,
    NodeKind.HTTP_CLIENT_CALL,
    NodeKind.GRPC_SERVICE,
    NodeKind.GRPC_METHOD,
    NodeKind.GRAPHQL_OPERATION,
    NodeKind.REDIS_KEY,
    NodeKind.MONGO_COLLECTION,
    NodeKind.ELASTICSEARCH_INDEX,
    NodeKind.S3_BUCKET,
    NodeKind.K8S_SERVICE,
    NodeKind.INFRA_SERVICE,
}

KIND_ALIASES = {
    "topic": {
        NodeKind.KAFKA_TOPIC,
        NodeKind.JMS_DESTINATION,
        NodeKind.RABBITMQ_QUEUE,
        NodeKind.RABBITMQ_EXCHANGE,
        NodeKind.NATS_SUBJECT,
        NodeKind.SQS_QUEUE,
        NodeKind.SNS_TOPIC,
    },
    "queue": {
        NodeKind.JMS_DESTINATION,
        NodeKind.RABBITMQ_QUEUE,
        NodeKind.SQS_QUEUE,
    },
    "http": {NodeKind.HTTP_ENDPOINT, NodeKind.HTTP_CLIENT_CALL},
    "http_endpoint": {NodeKind.HTTP_ENDPOINT},
    "endpoint": {
        NodeKind.HTTP_ENDPOINT,
        NodeKind.GRPC_METHOD,
        NodeKind.GRAPHQL_OPERATION,
        NodeKind.SOAP_OPERATION,
    },
    "db": {NodeKind.DB_TABLE},
    "db_table": {NodeKind.DB_TABLE},
    "table": {NodeKind.DB_TABLE},
    "bpmn": {NodeKind.BPMN_PROCESS, NodeKind.BPMN_TASK_TOPIC, NodeKind.BPMN_MESSAGE},
    "bpmn_process": {NodeKind.BPMN_PROCESS},
    "dmn": {NodeKind.DMN_DECISION},
    "soap": {NodeKind.SOAP_OPERATION},
    "soap_operation": {NodeKind.SOAP_OPERATION},
    "redis": {NodeKind.REDIS_KEY},
    "redis_key": {NodeKind.REDIS_KEY},
    "mongo": {NodeKind.MONGO_COLLECTION},
    "elasticsearch": {NodeKind.ELASTICSEARCH_INDEX},
    "s3": {NodeKind.S3_BUCKET},
    "s3_bucket": {NodeKind.S3_BUCKET},
    "schema": {NodeKind.SCHEMA_TYPE, NodeKind.GRPC_METHOD, NodeKind.HTTP_ENDPOINT},
    "cache": {NodeKind.REDIS_KEY},
    "storage": {NodeKind.S3_BUCKET, NodeKind.MONGO_COLLECTION, NodeKind.ELASTICSEARCH_INDEX},
    "artifact": {NodeKind.ARTIFACT},
    "grpc": {NodeKind.GRPC_SERVICE, NodeKind.GRPC_METHOD},
    "graphql": {NodeKind.GRAPHQL_OPERATION},
}


def compact_node(node: Node) -> dict[str, Any]:
    return {
        "id": node.id,
        "kind": str(node.kind),
        "name": node.name,
        "qualified_name": node.qualified_name,
        "repo": node.repo,
        "path": node.path,
        "start_line": node.start_line,
        "end_line": node.end_line,
    }


def node_repos(node: Node) -> set[str]:
    repos: set[str] = set()
    if node.repo:
        repos.add(node.repo)
    extra_repos = node.extra.get("repos") or []
    if isinstance(extra_repos, list):
        repos.update(str(item) for item in extra_repos if item)
    return repos


def normalize_path(path: str) -> str:
    value = path.replace("\\", "/").strip()
    while value.startswith("./"):
        value = value[2:]
    if value.startswith("a/") or value.startswith("b/"):
        value = value[2:]
    return value.lstrip("/")


def path_matches(node_path: str | None, changed: set[str]) -> bool:
    if not node_path:
        return False
    normalized = normalize_path(node_path)
    if normalized in changed:
        return True
    return any(
        normalized.endswith("/" + item) or item.endswith("/" + normalized) for item in changed
    )


def risk_for_kinds(kinds: set[NodeKind] | set[str]) -> str:
    normalized = {NodeKind(kind) if not isinstance(kind, NodeKind) else kind for kind in kinds}
    if normalized & HIGH_RISK_KINDS:
        return "high"
    if normalized & MEDIUM_RISK_KINDS:
        return "medium"
    return "low"


def expand_kind_filters(kinds: list[str] | None) -> set[NodeKind] | None:
    if not kinds:
        return None
    expanded: set[NodeKind] = set()
    known = {str(item): item for item in BOUNDARY_NODE_KINDS}
    for raw in kinds:
        key = raw.strip().lower()
        if not key:
            continue
        if key in KIND_ALIASES:
            expanded.update(KIND_ALIASES[key])
            continue
        if key in known:
            expanded.add(known[key])
            continue
        try:
            expanded.add(NodeKind(key))
        except ValueError:
            continue
    return expanded


def incident_locations(store: GraphStore, node: Node) -> list[dict[str, Any]]:
    locations: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str | None, int | None]] = set()
    if node.repo or node.path:
        key = (node.repo, node.path, node.start_line)
        seen.add(key)
        locations.append(
            {
                "repo": node.repo,
                "file": node.path,
                "line": node.start_line,
                "node": node.name,
                "kind": str(node.kind),
            }
        )
    outgoing, incoming = store.neighbors(node.id)
    for edge in (*outgoing, *incoming):
        other_id = edge.dst if edge.src == node.id else edge.src
        other = store.get_node(other_id)
        if other is None:
            continue
        line = edge.extra.get("line") if isinstance(edge.extra, dict) else None
        if not isinstance(line, int):
            line = other.start_line
        key = (other.repo, other.path, line if isinstance(line, int) else other.start_line)
        if key in seen:
            continue
        if other.repo or other.path:
            seen.add(key)
            locations.append(
                {
                    "repo": other.repo,
                    "file": other.path,
                    "line": line if isinstance(line, int) else other.start_line,
                    "node": other.name,
                    "kind": str(other.kind),
                    "edge": str(edge.kind),
                }
            )
    return locations


def neighbor_nodes(store: GraphStore, node_id: str) -> list[tuple[Edge, Node]]:
    outgoing, incoming = store.neighbors(node_id)
    result: list[tuple[Edge, Node]] = []
    for edge in (*outgoing, *incoming):
        other_id = edge.dst if edge.src == node_id else edge.src
        other = store.get_node(other_id)
        if other is not None:
            result.append((edge, other))
    return result


def is_boundary_node(node: Node) -> bool:
    return node.kind in BOUNDARY_NODE_KINDS or node.kind in SHARED_BOUNDARY_KINDS
