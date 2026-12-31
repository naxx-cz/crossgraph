"""Compact, token-budgeted payloads for MCP tool responses."""

from __future__ import annotations

import json
import os
from typing import Any

from crossgraph.evidence import compact_evidence

DEFAULT_TOKEN_BUDGET = 4000
MIN_TOKEN_BUDGET = 256
MAX_TOKEN_BUDGET = 32_000
CHARS_PER_TOKEN = 4

RISK_ORDER = {"high": 0, "medium": 1, "low": 2}
NODE_KIND_ORDER = {
    "kafka_topic": 0,
    "jms_destination": 0,
    "db_table": 0,
    "scheduled_job": 0,
    "rabbitmq_queue": 0,
    "rabbitmq_exchange": 0,
    "nats_subject": 0,
    "sqs_queue": 0,
    "sns_topic": 0,
    "schema_type": 0,
    "artifact": 0,
    "bpmn_process": 0,
    "bpmn_task_topic": 0,
    "bpmn_message": 0,
    "dmn_decision": 0,
    "soap_operation": 0,
    "scip_symbol": 1,
    "http_endpoint": 1,
    "http_client_call": 1,
    "grpc_service": 1,
    "grpc_method": 1,
    "graphql_operation": 1,
    "redis_key": 1,
    "mongo_collection": 1,
    "elasticsearch_index": 1,
    "s3_bucket": 1,
    "k8s_service": 1,
    "infra_service": 1,
    "symbol": 2,
    "file": 3,
    "repository": 4,
}
BOUNDARY_EDGE_PREFIXES = (
    "HTTP_",
    "SQL_",
    "SCHEDULES",
    "KAFKA_",
    "JMS_",
    "RABBITMQ_",
    "NATS_",
    "SQS_",
    "SNS_",
    "GRPC_",
    "GRAPHQL_",
    "OPENAPI_",
    "BPMN_",
    "DMN_",
    "SOAP_",
    "SCHEMA_",
    "REDIS_",
    "MONGO_",
    "ELASTICSEARCH_",
    "S3_",
    "SCIP_",
    "DEPENDS_ON",
    "PROVIDES_",
    "IMPORTS_BOM",
)
ORPHAN_BUCKETS = (
    "unresolved_clients",
    "unconsumed_producers",
    "missing_producers",
    "unimplemented_workflow_tasks",
    "unused_schemas",
    "unused_tables_or_datastores",
    "uncalled_endpoints",
)
LOCAL_EDGE_KINDS = {"CONTAINS", "DEFINES", "CALLS", "IMPORTS", "INHERITS"}
HINT = (
    "Raise token_budget, lower depth/max_depth, or narrow the query "
    "(repo, kind, start/target) to retrieve omitted items. "
    "Pass include_evidence=true for full edge evidence."
)


def resolve_token_budget(token_budget: int | None = None) -> int:
    if token_budget is None:
        raw = os.environ.get("CROSSGRAPH_MCP_TOKEN_BUDGET", "").strip()
        if raw:
            try:
                token_budget = int(raw)
            except ValueError:
                token_budget = DEFAULT_TOKEN_BUDGET
        else:
            token_budget = DEFAULT_TOKEN_BUDGET
    try:
        value = int(token_budget)
    except (TypeError, ValueError):
        value = DEFAULT_TOKEN_BUDGET
    return max(MIN_TOKEN_BUDGET, min(MAX_TOKEN_BUDGET, value))


def estimate_tokens(payload: Any) -> int:
    raw = json.dumps(payload, default=str, separators=(",", ":"), ensure_ascii=False)
    return max(1, (len(raw) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN)


def compact_value(value: Any) -> Any:
    if isinstance(value, dict):
        compacted = {key: compact_value(item) for key, item in value.items()}
        return {key: item for key, item in compacted.items() if item is not None and item != {}}
    if isinstance(value, list):
        return [compact_value(item) for item in value]
    return value


def compact_node(node: dict[str, Any] | None) -> dict[str, Any] | None:
    if not node:
        return None
    payload: dict[str, Any] = {
        "id": node.get("id"),
        "kind": node.get("kind"),
        "name": node.get("name"),
    }
    for key in ("repo", "path"):
        if node.get(key):
            payload[key] = node[key]
    line = node.get("start_line", node.get("line"))
    if line is not None:
        payload["line"] = line
    end_line = node.get("end_line")
    if end_line is not None and end_line != line:
        payload["end_line"] = end_line
    extra = node.get("extra")
    if isinstance(extra, dict) and extra:
        useful = {
            key: extra[key]
            for key in (
                "method",
                "path",
                "topic",
                "table",
                "queue",
                "exchange",
                "repos",
            )
            if extra.get(key) not in (None, "", [], {}) and extra.get(key) != node.get("name")
        }
        if useful:
            payload["extra"] = useful
    if "line_overlap" in node:
        payload["line_overlap"] = bool(node["line_overlap"])
    return compact_value(payload)


def compact_edge(edge: dict[str, Any], *, include_evidence: bool = False) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "src": edge.get("src"),
        "dst": edge.get("dst"),
        "kind": edge.get("kind"),
    }
    extra = edge.get("extra")
    if isinstance(extra, dict):
        useful = {
            key: extra[key]
            for key in ("line", "method", "path", "topic", "unresolved")
            if extra.get(key) not in (None, "", [], {})
        }
        if useful:
            payload["extra"] = useful
    payload.update(compact_evidence(edge, include_evidence=include_evidence))
    return compact_value(payload)


def format_list_repos(
    rows: list[dict[str, Any]], token_budget: int | None = None
) -> dict[str, Any]:
    items = [compact_value(row) for row in rows]
    return _budget_list(items, token_budget, item_label="repos")


def format_search_symbols(
    rows: list[dict[str, Any]], token_budget: int | None = None
) -> dict[str, Any]:
    items = [node for node in (compact_node(row) for row in rows) if node]
    items.sort(key=_node_rank)
    return _budget_list(items, token_budget, item_label="symbols")


def format_list_boundaries(
    rows: list[dict[str, Any]],
    token_budget: int | None = None,
    *,
    include_evidence: bool = False,
) -> dict[str, Any]:
    items = [_compact_boundary(row, include_evidence=include_evidence) for row in rows]
    items.sort(key=_node_rank)
    return _budget_list(items, token_budget, item_label="boundaries")


def format_symbol_context(
    payload: dict[str, Any],
    token_budget: int | None = None,
    *,
    include_evidence: bool = False,
) -> dict[str, Any]:
    if payload.get("error"):
        return _finalize(dict(payload), token_budget, omitted={})
    outgoing = [
        compact_edge(edge, include_evidence=include_evidence)
        for edge in payload.get("outgoing") or []
    ]
    incoming = [
        compact_edge(edge, include_evidence=include_evidence)
        for edge in payload.get("incoming") or []
    ]
    outgoing.sort(key=_edge_rank)
    incoming.sort(key=_edge_rank)
    neighbors = []
    seen: set[str] = set()
    for neighbor in payload.get("neighbors") or []:
        compacted = compact_node(neighbor)
        if compacted and compacted.get("id") not in seen:
            seen.add(str(compacted.get("id")))
            neighbors.append(
                compact_value(
                    {
                        "id": compacted.get("id"),
                        "kind": compacted.get("kind"),
                        "name": compacted.get("name"),
                        "repo": compacted.get("repo"),
                    }
                )
            )
    neighbors.sort(key=_node_rank)
    result = compact_value(
        {
            "node": compact_node(payload.get("node")),
            "file": compact_node(payload.get("file")),
            "outgoing": outgoing,
            "incoming": incoming,
            "neighbors": neighbors,
        }
    )
    return _fit_context(result, token_budget)


def format_trace(
    payload: dict[str, Any],
    token_budget: int | None = None,
    *,
    include_evidence: bool = False,
) -> dict[str, Any]:
    if payload.get("error"):
        return _finalize(dict(payload), token_budget, omitted={})
    start = compact_node(payload.get("start"))
    nodes = [
        node
        for node in (compact_node(item) for item in payload.get("nodes") or [])
        if node and node.get("kind") != "repository"
    ]
    nodes.sort(key=_node_rank)
    if start:
        nodes.sort(key=lambda node: 0 if node.get("id") == start.get("id") else 1)
    edges = [
        compact_edge(edge, include_evidence=include_evidence)
        for edge in payload.get("edges") or []
        if str(edge.get("kind") or "") not in LOCAL_EDGE_KINDS
    ]
    edges.sort(key=_edge_rank)
    hops = [_compact_trace_hop(hop) for hop in payload.get("hops") or []]
    hops.sort(key=_hop_rank)
    result = compact_value(
        {
            "start": start,
            "repos": payload.get("repos") or [],
            "hops": hops,
            "nodes": nodes,
            "edges": edges,
        }
    )
    return _fit_graph(result, token_budget, list_keys=("edges", "nodes", "hops"))


def format_blast_radius(
    payload: dict[str, Any],
    token_budget: int | None = None,
    *,
    include_evidence: bool = False,
) -> dict[str, Any]:
    if payload.get("error"):
        return _finalize(dict(payload), token_budget, omitted={})
    start = compact_node(payload.get("start"))
    nodes = [node for node in (compact_node(item) for item in payload.get("nodes") or []) if node]
    nodes.sort(key=_node_rank)
    if start:
        nodes.sort(key=lambda node: 0 if node.get("id") == start.get("id") else 1)
    edges = [
        compact_edge(edge, include_evidence=include_evidence)
        for edge in payload.get("edges") or []
        if str(edge.get("kind") or "") not in LOCAL_EDGE_KINDS
    ]
    edges.sort(key=_edge_rank)
    result = compact_value(
        {
            "start": start,
            "depth": payload.get("depth"),
            "affected_repos": payload.get("affected_repos") or [],
            "nodes": nodes,
            "edges": edges,
        }
    )
    return _fit_graph(result, token_budget, list_keys=("edges", "nodes"))


def format_impact(payload: dict[str, Any], token_budget: int | None = None) -> dict[str, Any]:
    if payload.get("error"):
        return _finalize(dict(payload), token_budget, omitted={})
    changed_files = []
    for item in payload.get("changed_files") or []:
        entry: dict[str, Any] = {"path": item.get("path")}
        if item.get("deleted"):
            entry["deleted"] = True
        if item.get("added"):
            entry["added"] = True
        hunks = item.get("hunks") or []
        if hunks:
            entry["hunks"] = hunks
        changed_files.append(compact_value(entry))
    touched_nodes = []
    changed_paths = {item.get("path") for item in payload.get("changed_files") or []}
    for node in payload.get("touched_nodes") or []:
        if node.get("kind") == "file" and node.get("path") in changed_paths:
            continue
        compacted = compact_node(node)
        if compacted:
            touched_nodes.append(compacted)
    touched_nodes.sort(key=lambda item: (0 if item.get("line_overlap") else 1, _node_rank(item)))
    boundaries: dict[str, list[dict[str, Any]]] = {}
    for kind, items in (payload.get("touched_boundaries") or {}).items():
        compacted_items = []
        for item in items:
            compacted = compact_node(item)
            if compacted:
                compacted_items.append(compacted)
        compacted_items.sort(
            key=lambda item: (0 if item.get("line_overlap") else 1, str(item.get("name")))
        )
        if compacted_items:
            boundaries[kind] = compacted_items
    impacted = []
    for item in payload.get("impacted_repos") or []:
        edge_types = [edge for edge in item.get("edge_types") or [] if edge not in LOCAL_EDGE_KINDS]
        impacted.append(
            compact_value(
                {
                    "repo": item.get("repo"),
                    "distance": item.get("distance"),
                    "risk": item.get("risk"),
                    "files": item.get("files") or [],
                    "boundaries": item.get("boundaries") or [],
                    "edge_types": edge_types,
                }
            )
        )
    origin = payload.get("repo")
    impacted.sort(
        key=lambda item: (
            0 if item.get("repo") == origin else 1,
            RISK_ORDER.get(str(item.get("risk")), 9),
            int(item.get("distance") or 0),
            str(item.get("repo") or ""),
        )
    )
    result = compact_value(
        {
            "repo": payload.get("repo"),
            "source": payload.get("source"),
            "max_depth": payload.get("max_depth"),
            "summary": payload.get("summary"),
            "changed_files": changed_files,
            "touched_boundaries": boundaries,
            "impacted_repos": impacted,
            "touched_nodes": touched_nodes,
            "recommended_checks": payload.get("recommended_checks") or [],
        }
    )
    return _fit_impact(result, token_budget)


def format_orphans(payload: dict[str, Any], token_budget: int | None = None) -> dict[str, Any]:
    if payload.get("error"):
        return _finalize(dict(payload), token_budget, omitted={})
    result: dict[str, Any] = {
        "repo": payload.get("repo"),
        "kinds": payload.get("kinds"),
        "counts": payload.get("counts") or {},
        "total": payload.get("total") or 0,
        "summary": payload.get("summary"),
    }
    for bucket in ORPHAN_BUCKETS:
        items = [_compact_orphan(item) for item in payload.get(bucket) or []]
        items.sort(key=lambda item: (str(item.get("repo") or ""), str(item.get("name") or "")))
        if items:
            result[bucket] = items
    return _fit_orphans(compact_value(result), token_budget)


def format_flow(
    payload: dict[str, Any],
    token_budget: int | None = None,
    *,
    include_evidence: bool = False,
) -> dict[str, Any]:
    if payload.get("error"):
        return _finalize(dict(payload), token_budget, omitted={})
    hops = [
        _compact_flow_hop(hop, include_evidence=include_evidence)
        for hop in payload.get("hops") or []
    ]
    hops.sort(key=lambda hop: int(hop.get("step") or 0))
    budget = resolve_token_budget(token_budget)
    result = compact_value(
        {
            "start": compact_node(payload.get("start")),
            "target": compact_node(payload.get("target")),
            "direction": payload.get("direction"),
            "max_depth": payload.get("max_depth"),
            "mode": payload.get("mode"),
            "repos_involved": payload.get("repos_involved") or [],
            "summary": _flow_summary(payload),
            "hops": hops,
            "mermaid": _compact_mermaid(hops, payload.get("start") or {}),
        }
    )
    if budget >= 8000 and payload.get("narrative"):
        result["narrative"] = payload.get("narrative")
    return _fit_flow(result, token_budget)


def _compact_boundary(row: dict[str, Any], *, include_evidence: bool = False) -> dict[str, Any]:
    node = compact_node(row) or {}
    edges = []
    seen: set[tuple[Any, Any, Any]] = set()
    for edge in (*(row.get("outgoing") or []), *(row.get("incoming") or [])):
        compacted = compact_edge(edge, include_evidence=include_evidence)
        key = (compacted.get("src"), compacted.get("dst"), compacted.get("kind"))
        if key in seen:
            continue
        seen.add(key)
        edges.append(compacted)
    edges.sort(key=_edge_rank)
    if edges:
        node["edges"] = edges
    return node


def _compact_orphan(item: dict[str, Any]) -> dict[str, Any]:
    node = compact_node(item) or {}
    locations = item.get("locations") or []
    extra_locations = []
    primary = (item.get("repo"), item.get("file") or item.get("path"), item.get("line"))
    for location in locations:
        key = (location.get("repo"), location.get("file"), location.get("line"))
        if key == primary or not any(key):
            continue
        extra_locations.append(
            compact_value(
                {
                    "repo": location.get("repo"),
                    "file": location.get("file"),
                    "line": location.get("line"),
                }
            )
        )
    payload = {
        **node,
        "reason": item.get("reason"),
        "repo": item.get("repo") or node.get("repo"),
        "file": item.get("file") or item.get("path") or node.get("path"),
        "line": item.get("line") if item.get("line") is not None else node.get("line"),
    }
    if extra_locations:
        payload["also_at"] = extra_locations[:5]
    payload.pop("path", None)
    return compact_value(payload)


def _compact_trace_hop(hop: dict[str, Any]) -> dict[str, Any]:
    src = hop.get("src")
    dst = hop.get("dst")
    src_id = src.get("id") if isinstance(src, dict) else src
    dst_id = dst.get("id") if isinstance(dst, dict) else dst
    return compact_value(
        {
            "kind": hop.get("kind"),
            "src": src_id,
            "dst": dst_id,
            "from_repo": hop.get("from_repo"),
            "to_repo": hop.get("to_repo"),
        }
    )


def _compact_flow_hop(hop: dict[str, Any], *, include_evidence: bool = False) -> dict[str, Any]:
    payload = {
        "step": hop.get("step"),
        "edge_type": hop.get("edge_type"),
        "from_repo": hop.get("from_repo"),
        "from_node": hop.get("from_node"),
        "from_id": hop.get("from_id"),
        "to_repo": hop.get("to_repo"),
        "to_node": hop.get("to_node"),
        "to_id": hop.get("to_id"),
        "boundary": hop.get("boundary"),
        "file": hop.get("file"),
        "line": hop.get("line"),
        "confidence": hop.get("confidence"),
        "rule": hop.get("rule"),
    }
    evidence = hop.get("evidence")
    summary = hop.get("evidence_summary")
    if include_evidence and isinstance(evidence, list):
        payload["evidence"] = evidence
    elif summary:
        payload["evidence"] = summary
    elif isinstance(evidence, str):
        payload["evidence"] = evidence
    return compact_value(payload)


def _compact_mermaid(hops: list[dict[str, Any]], start: dict[str, Any]) -> str:
    lines = ["flowchart LR"]
    if not hops:
        label = _mermaid_label(start.get("repo"), start.get("name"))
        lines.append(f'  n0["{label}"]')
        return "\n".join(lines)
    ids: dict[str, str] = {}

    def mid(node_id: str) -> str:
        if node_id not in ids:
            ids[node_id] = f"n{len(ids)}"
        return ids[node_id]

    seen: set[str] = set()
    for hop in hops:
        src_id = mid(str(hop.get("from_id") or hop.get("from_node") or "src"))
        dst_id = mid(str(hop.get("to_id") or hop.get("to_node") or "dst"))
        if src_id not in seen:
            lines.append(
                f'  {src_id}["{_mermaid_label(hop.get("from_repo"), hop.get("from_node"))}"]'
            )
            seen.add(src_id)
        if dst_id not in seen:
            lines.append(f'  {dst_id}["{_mermaid_label(hop.get("to_repo"), hop.get("to_node"))}"]')
            seen.add(dst_id)
        lines.append(f"  {src_id} -->|{hop.get('edge_type')}| {dst_id}")
    return "\n".join(lines)


def _mermaid_label(repo: Any, name: Any) -> str:
    text = f"{repo}: {name}" if repo else str(name or "")
    return text.replace('"', "'")


def _flow_summary(payload: dict[str, Any]) -> str:
    hops = payload.get("hops") or []
    start = payload.get("start") or {}
    repos = payload.get("repos_involved") or []
    start_name = start.get("name") or "start"
    if not hops:
        return str(payload.get("narrative") or f"No hops from {start_name}.")
    cross = [
        hop
        for hop in hops
        if hop.get("from_repo")
        and hop.get("to_repo")
        and hop.get("from_repo") != hop.get("to_repo")
    ]
    return (
        f"{len(hops)} hop(s) from {start_name} across {len(repos)} repo(s)"
        + (f"; {len(cross)} cross-repo hop(s)" if cross else "")
        + "."
    )


def _node_rank(node: dict[str, Any]) -> tuple[int, str, str]:
    return (
        NODE_KIND_ORDER.get(str(node.get("kind")), 5),
        str(node.get("repo") or ""),
        str(node.get("name") or ""),
    )


def _edge_rank(edge: dict[str, Any]) -> tuple[int, str]:
    kind = str(edge.get("kind") or "")
    boundary = (
        0
        if kind.startswith(BOUNDARY_EDGE_PREFIXES) or kind in {"DEPENDS_ON", "DEPENDS_ON_ARTIFACT"}
        else 1
    )
    return (boundary, kind)


def _hop_rank(hop: dict[str, Any]) -> tuple[int, str]:
    cross = (
        0
        if hop.get("from_repo")
        and hop.get("to_repo")
        and hop.get("from_repo") != hop.get("to_repo")
        else 1
    )
    return (cross, str(hop.get("kind") or hop.get("edge_type") or ""))


def _budget_list(
    items: list[dict[str, Any]], token_budget: int | None, *, item_label: str
) -> dict[str, Any]:
    budget = resolve_token_budget(token_budget)
    kept = list(items)
    omitted = 0
    payload = {"items": kept, "total": len(items)}
    while (
        kept
        and _finalize(payload, budget, omitted={item_label: omitted} if omitted else {})[
            "estimated_tokens"
        ]
        > budget
    ):
        kept.pop()
        omitted += 1
        payload = {"items": kept, "total": len(items)}
    return _finalize(payload, budget, omitted={item_label: omitted} if omitted else {})


def _fit_context(payload: dict[str, Any], token_budget: int | None) -> dict[str, Any]:
    budget = resolve_token_budget(token_budget)
    omitted: dict[str, int] = {}
    working = dict(payload)
    for key in ("neighbors", "outgoing", "incoming"):
        items = list(working.get(key) or [])
        dropped = 0
        while items and _over_budget(working, budget, omitted):
            items.pop()
            dropped += 1
            working[key] = items
        if dropped:
            omitted[key] = dropped
        if not items:
            working.pop(key, None)
    return _finalize(working, budget, omitted=omitted)


def _fit_graph(
    payload: dict[str, Any],
    token_budget: int | None,
    *,
    list_keys: tuple[str, ...],
    drop_keys: tuple[str, ...] = (),
) -> dict[str, Any]:
    budget = resolve_token_budget(token_budget)
    working = dict(payload)
    omitted: dict[str, int] = {}
    if _over_budget(working, budget, omitted):
        for key in drop_keys:
            if key in working:
                omitted[key] = len(working.get(key) or {})
                working.pop(key, None)
            if not _over_budget(working, budget, omitted):
                break
    for key in list_keys:
        items = list(working.get(key) or [])
        dropped = 0
        min_keep = 1 if key in {"nodes", "hops"} and items else 0
        while len(items) > min_keep and _over_budget(working, budget, omitted):
            if key == "nodes":
                drop_at = _lowest_value_node_index(items, working)
                items.pop(drop_at)
            else:
                items.pop()
            dropped += 1
            working[key] = items
        if dropped:
            omitted[key] = dropped
    return _finalize(working, budget, omitted=omitted)


def _lowest_value_node_index(nodes: list[dict[str, Any]], payload: dict[str, Any]) -> int:
    referenced = {str((payload.get("start") or {}).get("id") or "")}
    for hop in payload.get("hops") or []:
        referenced.add(str(hop.get("src") or ""))
        referenced.add(str(hop.get("dst") or ""))
        referenced.add(str(hop.get("from_id") or ""))
        referenced.add(str(hop.get("to_id") or ""))
    for index in range(len(nodes) - 1, -1, -1):
        if str(nodes[index].get("id") or "") not in referenced:
            return index
    return len(nodes) - 1


def _fit_impact(payload: dict[str, Any], token_budget: int | None) -> dict[str, Any]:
    budget = resolve_token_budget(token_budget)
    working = dict(payload)
    omitted: dict[str, int] = {}
    for key in ("recommended_checks", "touched_nodes", "impacted_repos", "changed_files"):
        items = list(working.get(key) or [])
        dropped = 0
        min_keep = 1 if key in {"impacted_repos", "changed_files"} and items else 0
        while len(items) > min_keep and _over_budget(working, budget, omitted):
            items.pop()
            dropped += 1
            working[key] = items
        if dropped:
            omitted[key] = dropped
    if _over_budget(working, budget, omitted):
        for repo in working.get("impacted_repos") or []:
            files = list(repo.get("files") or [])
            dropped = 0
            while files and _over_budget(working, budget, omitted):
                files.pop()
                dropped += 1
                repo["files"] = files
            if dropped:
                omitted["files"] = omitted.get("files", 0) + dropped
    return _finalize(working, budget, omitted=omitted)


def _fit_orphans(payload: dict[str, Any], token_budget: int | None) -> dict[str, Any]:
    budget = resolve_token_budget(token_budget)
    working = dict(payload)
    omitted: dict[str, int] = {}
    for bucket in reversed(ORPHAN_BUCKETS):
        items = list(working.get(bucket) or [])
        dropped = 0
        while items and _over_budget(working, budget, omitted):
            items.pop()
            dropped += 1
            if items:
                working[bucket] = items
            else:
                working.pop(bucket, None)
        if dropped:
            omitted[bucket] = dropped
    return _finalize(working, budget, omitted=omitted)


def _fit_flow(payload: dict[str, Any], token_budget: int | None) -> dict[str, Any]:
    budget = resolve_token_budget(token_budget)
    working = dict(payload)
    omitted: dict[str, int] = {}
    if _over_budget(working, budget, omitted) and working.get("mermaid"):
        omitted["mermaid"] = 1
        working.pop("mermaid", None)
    if _over_budget(working, budget, omitted) and working.get("narrative"):
        omitted["narrative"] = 1
        working["summary"] = _flow_summary(working)
        working.pop("narrative", None)
    hops = list(working.get("hops") or [])
    dropped = 0
    while hops and _over_budget(working, budget, omitted):
        hops.pop()
        dropped += 1
        working["hops"] = hops
    if dropped:
        omitted["hops"] = dropped
    return _finalize(working, budget, omitted=omitted)


def _over_budget(payload: dict[str, Any], budget: int, omitted: dict[str, int]) -> bool:
    return _finalize(payload, budget, omitted=omitted)["estimated_tokens"] > budget


def _finalize(
    payload: dict[str, Any], token_budget: int | None, *, omitted: dict[str, int]
) -> dict[str, Any]:
    budget = (
        token_budget
        if isinstance(token_budget, int) and token_budget >= MIN_TOKEN_BUDGET
        else resolve_token_budget(token_budget)
    )
    truncated = any(count > 0 for count in omitted.values())
    result = compact_value(_with_meta(payload, budget, omitted=omitted, truncated=truncated))
    result["truncated"] = truncated
    result["token_budget"] = budget
    result["estimated_tokens"] = estimate_tokens(result)
    if result["estimated_tokens"] > budget and not truncated:
        result["truncated"] = True
        result["hint"] = HINT
        result["estimated_tokens"] = estimate_tokens(result)
    elif truncated:
        result["estimated_tokens"] = estimate_tokens(result)
    return result


def _with_meta(
    payload: dict[str, Any],
    budget: int,
    *,
    omitted: dict[str, int],
    truncated: bool,
) -> dict[str, Any]:
    result = dict(payload)
    result["token_budget"] = budget
    result["truncated"] = truncated
    if truncated:
        result["omitted"] = {key: value for key, value in omitted.items() if value}
        result["hint"] = HINT
    return result
