"""Confidence, matching rules, and source evidence for graph edges."""

from __future__ import annotations

from typing import Any

from crossgraph.models import (
    BOUNDARY_EDGES,
    INTRA_REPO_EDGES,
    Edge,
    EdgeKind,
    Graph,
    Node,
    NodeKind,
)

SCHEMA_VERSION = 2

DEFAULT_RULES: dict[EdgeKind, tuple[str, float]] = {
    EdgeKind.HTTP_CALLS: ("http_method_path", 0.9),
    EdgeKind.OPENAPI_DEFINES: ("openapi_method_path", 0.9),
    EdgeKind.KAFKA_PRODUCES: ("kafka_topic_name", 0.92),
    EdgeKind.KAFKA_CONSUMES: ("kafka_topic_name", 0.92),
    EdgeKind.JMS_SENDS: ("jms_destination_name", 0.9),
    EdgeKind.JMS_CONSUMES: ("jms_destination_name", 0.9),
    EdgeKind.RABBITMQ_PUBLISHES: ("rabbitmq_destination", 0.88),
    EdgeKind.RABBITMQ_CONSUMES: ("rabbitmq_queue_name", 0.9),
    EdgeKind.NATS_PUBLISHES: ("nats_subject_name", 0.9),
    EdgeKind.NATS_CONSUMES: ("nats_subject_name", 0.9),
    EdgeKind.SQS_SENDS: ("sqs_queue_name", 0.9),
    EdgeKind.SQS_CONSUMES: ("sqs_queue_name", 0.9),
    EdgeKind.SNS_PUBLISHES: ("sns_topic_name", 0.9),
    EdgeKind.SQL_READS: ("sql_table_name", 0.9),
    EdgeKind.SQL_WRITES: ("sql_table_name", 0.9),
    EdgeKind.SCHEDULES: ("scheduled_job_name", 0.85),
    EdgeKind.SQL_DEFINES: ("sql_table_define", 0.93),
    EdgeKind.SQL_REFERENCES: ("sql_foreign_key", 0.9),
    EdgeKind.GRPC_CALLS: ("grpc_method_name", 0.9),
    EdgeKind.GRAPHQL_CALLS: ("graphql_operation_name", 0.88),
    EdgeKind.SOAP_CALLS: ("soap_operation_name", 0.88),
    EdgeKind.BPMN_DELEGATES_TO: ("bpmn_delegate_ref", 0.8),
    EdgeKind.DEPENDS_ON: ("artifact_or_infra_dependency", 0.85),
    EdgeKind.DEPENDS_ON_ARTIFACT: ("artifact_coordinate", 0.9),
    EdgeKind.PROVIDES_ARTIFACT: ("artifact_coordinate", 0.9),
}

HTTP_MATCH_CONFIDENCE = {
    "exact": 0.96,
    "param": 0.86,
    "suffix": 0.68,
}


def annotate_graph(graph: Graph) -> Graph:
    """Fill missing confidence, rule, and evidence on every persisted edge."""
    for edge in graph.edges.values():
        src = graph.nodes.get(edge.src)
        dst = graph.nodes.get(edge.dst)
        annotate_edge(edge, src, dst)
    return graph


def annotate_edge(edge: Edge, src: Node | None, dst: Node | None) -> Edge:
    if not edge.rule or edge.confidence is None:
        rule, confidence = infer_rule(edge, src, dst)
        edge.rule = edge.rule or rule
        if edge.confidence is None:
            edge.confidence = confidence
    if not edge.evidence:
        edge.evidence = collect_evidence(edge, src, dst)
    edge.extra.setdefault("rule", edge.rule)
    if edge.confidence is not None:
        edge.extra.setdefault("confidence", edge.confidence)
    return edge


def infer_rule(edge: Edge, src: Node | None, dst: Node | None) -> tuple[str, float]:
    extra = edge.extra or {}
    if extra.get("rule") and extra.get("confidence") is not None:
        try:
            return str(extra["rule"]), float(extra["confidence"])
        except (TypeError, ValueError):
            pass
    if edge.kind == EdgeKind.HTTP_CALLS:
        match = str(extra.get("path_match") or extra.get("match") or "")
        if extra.get("resolved_via") == "infra" and match in HTTP_MATCH_CONFIDENCE:
            return f"http_{match}_infra", min(0.98, HTTP_MATCH_CONFIDENCE[match] + 0.02)
        if match in HTTP_MATCH_CONFIDENCE:
            return f"http_method_path_{match}", HTTP_MATCH_CONFIDENCE[match]
        if extra.get("resolved_via") == "infra":
            return "http_method_path_infra", 0.94
        return DEFAULT_RULES[EdgeKind.HTTP_CALLS]
    if edge.kind == EdgeKind.RABBITMQ_PUBLISHES and extra.get("linked"):
        routing = str(extra.get("routing_key") or "")
        queue_name = dst.name if dst is not None else ""
        if routing and queue_name and routing == queue_name:
            return "rabbitmq_routing_key_exact", 0.9
        if routing and queue_name and (routing in queue_name or queue_name.endswith(routing)):
            return "rabbitmq_routing_key_heuristic", 0.62
        return "rabbitmq_routing_key", 0.75
    if edge.kind == EdgeKind.BPMN_DELEGATES_TO:
        kind = str(extra.get("delegate_kind") or "")
        ref = str(extra.get("delegate") or "")
        if kind == "class" or "." in ref:
            return "bpmn_delegate_class", 0.94
        if kind == "bean":
            return "bpmn_delegate_bean", 0.82
        return "bpmn_delegate_name", 0.7
    if edge.kind in DEFAULT_RULES:
        return DEFAULT_RULES[edge.kind]
    if edge.kind in BOUNDARY_EDGES:
        return f"{str(edge.kind).lower()}_boundary", 0.84
    if edge.kind in INTRA_REPO_EDGES:
        return f"{str(edge.kind).lower()}_local", 0.8
    return "extracted_edge", 0.75


def collect_evidence(edge: Edge, src: Node | None, dst: Node | None) -> list[dict[str, Any]]:
    sites: list[dict[str, Any]] = []
    extra = edge.extra or {}
    line = extra.get("line") if isinstance(extra.get("line"), int) else None
    _append_site(sites, src, role="src", line=line)
    _append_site(sites, dst, role="dst", line=None if (dst and dst.kind in _SHARED_KINDS) else line)
    if dst is not None and dst.kind in _SHARED_KINDS:
        sites.append(
            {
                "role": "boundary",
                "kind": str(dst.kind),
                "name": dst.name,
                "id": dst.id,
            }
        )
    counterpart = extra.get("server_evidence") or extra.get("dst_evidence")
    if isinstance(counterpart, dict):
        sites.append({"role": "dst", **counterpart})
    return _dedupe_sites(sites)


def summarize_evidence(evidence: list[dict[str, Any]] | None) -> str | None:
    if not evidence:
        return None
    parts: list[str] = []
    for site in evidence:
        rendered = format_site(site)
        if rendered and rendered not in parts:
            parts.append(rendered)
    if not parts:
        return None
    return " → ".join(parts[:4])


def format_site(site: dict[str, Any]) -> str | None:
    path = site.get("path") or site.get("file")
    repo = site.get("repo")
    line = site.get("line")
    name = site.get("name")
    if path:
        location = f"{path}:{line}" if isinstance(line, int) else str(path)
        return f"{repo}:{location}" if repo else location
    if name:
        return f"{repo}:{name}" if repo else str(name)
    return None


def compact_evidence(
    edge: dict[str, Any] | Edge,
    *,
    include_evidence: bool = False,
) -> dict[str, Any]:
    payload = edge.to_dict() if isinstance(edge, Edge) else dict(edge)
    evidence = payload.get("evidence") or (payload.get("extra") or {}).get("evidence") or []
    if not isinstance(evidence, list):
        evidence = []
    summary = summarize_evidence(evidence)
    result: dict[str, Any] = {}
    confidence = payload.get("confidence")
    if confidence is None:
        confidence = (payload.get("extra") or {}).get("confidence")
    rule = payload.get("rule") or (payload.get("extra") or {}).get("rule")
    if confidence is not None:
        result["confidence"] = confidence
    if rule:
        result["rule"] = rule
    if include_evidence and evidence:
        result["evidence"] = evidence
    elif summary:
        result["evidence"] = summary
    return result


def edge_record(edge: Edge, src: Node | None = None, dst: Node | None = None) -> dict[str, Any]:
    annotate_edge(edge, src, dst)
    return edge.to_dict()


_SHARED_KINDS = {
    NodeKind.DB_TABLE,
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
    NodeKind.ARTIFACT,
    NodeKind.SCHEMA_TYPE,
    NodeKind.SOAP_OPERATION,
    NodeKind.REDIS_KEY,
    NodeKind.MONGO_COLLECTION,
    NodeKind.ELASTICSEARCH_INDEX,
    NodeKind.S3_BUCKET,
    NodeKind.BPMN_PROCESS,
    NodeKind.BPMN_TASK_TOPIC,
    NodeKind.BPMN_MESSAGE,
    NodeKind.DMN_DECISION,
}


def _append_site(
    sites: list[dict[str, Any]],
    node: Node | None,
    *,
    role: str,
    line: int | None,
) -> None:
    if node is None:
        return
    if node.kind in _SHARED_KINDS and not node.path:
        return
    if not (node.repo or node.path or node.start_line is not None):
        return
    site: dict[str, Any] = {"role": role, "kind": str(node.kind), "name": node.name, "id": node.id}
    if node.repo:
        site["repo"] = node.repo
    if node.path:
        site["path"] = node.path
    site_line = line if isinstance(line, int) else node.start_line
    if isinstance(site_line, int):
        site["line"] = site_line
    sites.append(site)


def _dedupe_sites(sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for site in sites:
        key = (
            site.get("role"),
            site.get("id"),
            site.get("repo"),
            site.get("path"),
            site.get("line"),
            site.get("name"),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(site)
    return unique
