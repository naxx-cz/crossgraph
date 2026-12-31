"""Mermaid and static HTML export for blast-radius and impact-diff subgraphs."""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections import defaultdict
from typing import Any

from crossgraph.evidence import compact_evidence, summarize_evidence
from crossgraph.models import INTRA_REPO_EDGES
from crossgraph.query.compact import (
    DEFAULT_TOKEN_BUDGET,
    LOCAL_EDGE_KINDS,
    estimate_tokens,
    resolve_token_budget,
)
from crossgraph.query.impact import impact_subgraph
from crossgraph.store import GraphStore

DEFAULT_MAX_ITEMS = 25
GITHUB_COMMENT_CHAR_LIMIT = 65_536
MERMAID_CDN = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"
MERMAID_SAFE = re.compile(r"[^A-Za-z0-9_]")
SHARED_GROUP = "shared"
EXPORT_FORMATS = ("json", "mermaid", "html")
EXPORT_HINT = (
    "Raise token_budget or max_items, lower depth/max_depth, or narrow the query "
    "to include omitted diagram items."
)
KIND_RANK = {
    "kafka_topic": 0,
    "jms_destination": 0,
    "db_table": 0,
    "rabbitmq_queue": 0,
    "rabbitmq_exchange": 0,
    "nats_subject": 0,
    "sqs_queue": 0,
    "sns_topic": 0,
    "schema_type": 0,
    "artifact": 0,
    "bpmn_process": 0,
    "http_endpoint": 1,
    "http_client_call": 1,
    "grpc_method": 1,
    "graphql_operation": 1,
    "k8s_service": 1,
    "infra_service": 1,
    "redis_key": 1,
    "mongo_collection": 1,
    "elasticsearch_index": 1,
    "s3_bucket": 1,
    "file": 2,
    "symbol": 3,
    "scip_symbol": 3,
    "repository": 9,
}
EDGE_LABELS = {
    "HTTP_CALLS": "HTTP",
    "OPENAPI_DEFINES": "HTTP",
    "KAFKA_PRODUCES": "Kafka topic",
    "KAFKA_CONSUMES": "Kafka topic",
    "JMS_SENDS": "JMS",
    "JMS_CONSUMES": "JMS",
    "SQL_READS": "SQL table",
    "SQL_WRITES": "SQL table",
    "SCHEDULES": "scheduled job",
    "SQL_DEFINES": "SQL table",
    "SQL_REFERENCES": "SQL table",
    "DEPENDS_ON": "K8s",
    "RABBITMQ_PUBLISHES": "RabbitMQ",
    "RABBITMQ_CONSUMES": "RabbitMQ",
    "NATS_PUBLISHES": "NATS",
    "NATS_CONSUMES": "NATS",
    "SQS_SENDS": "SQS",
    "SQS_CONSUMES": "SQS",
    "SNS_PUBLISHES": "SNS",
    "GRPC_CALLS": "gRPC",
    "GRPC_DEFINES": "gRPC",
    "GRPC_IMPLEMENTS": "gRPC",
    "GRAPHQL_CALLS": "GraphQL",
    "GRAPHQL_DEFINES": "GraphQL",
    "GRAPHQL_RESOLVES": "GraphQL",
    "CALLS": "calls",
}


def normalize_export_format(value: str | None, *, default: str = "json") -> str:
    fmt = (value or default).strip().lower()
    if fmt not in EXPORT_FORMATS:
        raise ValueError("format must be json, mermaid, or html")
    return fmt


def mermaid_id(value: str, *, prefix: str = "n") -> str:
    """Return a Mermaid-safe node or subgraph identifier."""
    cleaned = MERMAID_SAFE.sub("_", str(value))
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"{prefix}_{cleaned}"
    digest = hashlib.sha1(str(value).encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
    return f"{cleaned[:48]}_{digest}"


def escape_mermaid_label(value: Any) -> str:
    """Escape a Mermaid node, subgraph, or edge label."""
    text = str(value if value is not None else "")
    text = text.replace("\r", " ").replace("\n", " ")
    replacements = (
        ("#", "#35;"),
        ('"', "#quot;"),
        ("|", "#124;"),
    )
    for source, target in replacements:
        text = text.replace(source, target)
    return text


def edge_kind_label(
    kind: str, src: dict[str, Any] | None = None, dst: dict[str, Any] | None = None
) -> str:
    kinds = {str((src or {}).get("kind") or ""), str((dst or {}).get("kind") or "")}
    if kind == "DEPENDS_ON" and kinds & {"k8s_service", "infra_service"}:
        return "K8s"
    if kind == "DEPENDS_ON":
        return "depends on"
    return EDGE_LABELS.get(kind, kind.replace("_", " ").strip() or "edge")


def node_group(node: dict[str, Any]) -> str:
    repo = node.get("repo")
    if repo:
        return str(repo)
    extra_repos = []
    extra = node.get("extra")
    if isinstance(extra, dict):
        extra_repos = [str(item) for item in extra.get("repos") or [] if item]
    repos = [str(item) for item in node.get("repos") or [] if item] or extra_repos
    unique = sorted(set(repos))
    if len(unique) == 1:
        return unique[0]
    return SHARED_GROUP


def collect_impact_graph(store: GraphStore, impact: dict[str, Any]) -> dict[str, Any]:
    nodes, edges = impact_subgraph(store, impact)
    seeds = []
    for node in impact.get("touched_nodes") or []:
        if node.get("id"):
            seeds.append(str(node["id"]))
    for items in (impact.get("touched_boundaries") or {}).values():
        for item in items:
            if item.get("id"):
                seeds.append(str(item["id"]))
    return {
        "title": f"Impact diff: {impact.get('repo') or 'repository'}",
        "summary": impact.get("summary") or "",
        "origin_repo": impact.get("repo"),
        "nodes": nodes,
        "edges": edges,
        "seeds": seeds,
        "impacted_repos": impact.get("impacted_repos") or [],
        "changed_files": impact.get("changed_files") or [],
        "error": impact.get("error"),
    }


def collect_blast_graph(blast: dict[str, Any]) -> dict[str, Any]:
    start = blast.get("start") or {}
    start_id = start.get("id")
    return {
        "title": f"Blast radius: {start.get('name') or start_id or 'node'}",
        "summary": (
            f"Blast radius of {start.get('name') or start_id} "
            f"across {len(blast.get('affected_repos') or [])} repo(s)."
        ),
        "origin_repo": start.get("repo"),
        "nodes": blast.get("nodes") or [],
        "edges": blast.get("edges") or [],
        "seeds": [str(start_id)] if start_id else [],
        "impacted_repos": [{"repo": name} for name in blast.get("affected_repos") or []],
        "changed_files": [],
        "error": blast.get("error"),
        "start": start,
    }


def select_diagram(
    graph: dict[str, Any],
    *,
    max_items: int | None = None,
    token_budget: int | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """Keep a readable subset of nodes and edges and mark truncation."""
    limit = DEFAULT_MAX_ITEMS if max_items is None else max(1, int(max_items))
    budget = resolve_token_budget(
        token_budget if token_budget is not None else DEFAULT_TOKEN_BUDGET
    )
    nodes = [_normalize_node(item) for item in graph.get("nodes") or [] if item]
    nodes = [
        item for item in nodes if item.get("kind") not in {"repository", "symbol", "scip_symbol"}
    ]
    if not nodes:
        nodes = [
            _normalize_node(item)
            for item in graph.get("nodes") or []
            if item and item.get("kind") != "repository"
        ]
    by_id = {str(item["id"]): item for item in nodes if item.get("id")}
    edges = []
    for edge in graph.get("edges") or []:
        kind = str(edge.get("kind") or "")
        if kind in LOCAL_EDGE_KINDS or kind in INTRA_REPO_EDGES:
            continue
        src = str(edge.get("src") or "")
        dst = str(edge.get("dst") or "")
        if src not in by_id or dst not in by_id:
            continue
        edges.append(_normalize_edge(edge, include_evidence=include_evidence))
    seeds = {str(item) for item in graph.get("seeds") or [] if item}
    ranked_nodes = sorted(
        by_id.values(), key=lambda item: _node_sort_key(item, seeds, graph.get("origin_repo"))
    )
    ranked_edges = sorted(edges, key=_edge_sort_key)

    selected_nodes = ranked_nodes[:limit]
    selected_ids = {str(item["id"]) for item in selected_nodes}
    selected_edges = [
        edge for edge in ranked_edges if edge["src"] in selected_ids and edge["dst"] in selected_ids
    ]
    omitted_nodes = max(0, len(ranked_nodes) - len(selected_nodes))
    omitted_edges = max(0, len(ranked_edges) - len(selected_edges))

    def current_payload() -> dict[str, Any]:
        return {
            "nodes": selected_nodes,
            "edges": selected_edges,
            "truncated": bool(omitted_nodes or omitted_edges),
        }

    while (selected_nodes or selected_edges) and estimate_tokens(
        {
            "mermaid": render_mermaid(
                {
                    **graph,
                    **current_payload(),
                    "omitted": {"nodes": omitted_nodes, "edges": omitted_edges},
                }
            ),
            "nodes": selected_nodes,
            "edges": selected_edges,
        }
    ) > budget:
        if selected_edges and len(selected_edges) > max(1, len(selected_nodes) - 1):
            selected_edges.pop()
            omitted_edges += 1
            continue
        drop_at = _drop_index(selected_nodes, seeds)
        if drop_at is None:
            break
        dropped = selected_nodes.pop(drop_at)
        omitted_nodes += 1
        dropped_id = str(dropped.get("id"))
        kept_edges = [
            edge
            for edge in selected_edges
            if edge["src"] != dropped_id and edge["dst"] != dropped_id
        ]
        omitted_edges += len(selected_edges) - len(kept_edges)
        selected_edges = kept_edges

    truncated = bool(omitted_nodes or omitted_edges)
    omitted = {}
    if omitted_nodes:
        omitted["nodes"] = omitted_nodes
    if omitted_edges:
        omitted["edges"] = omitted_edges
    return {
        **graph,
        "nodes": selected_nodes,
        "edges": selected_edges,
        "truncated": truncated,
        "omitted": omitted,
        "max_items": limit,
        "token_budget": budget,
    }


def render_mermaid(graph: dict[str, Any]) -> str:
    """Render a flowchart with nodes grouped by repository subgraph."""
    if graph.get("error"):
        return 'flowchart LR\n  error["' + escape_mermaid_label(graph["error"]) + '"]'
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    lines = ["flowchart LR"]
    if graph.get("truncated"):
        omitted = graph.get("omitted") or {}
        note = (
            f"truncated: omitted {omitted.get('nodes', 0)} node(s) "
            f"and {omitted.get('edges', 0)} edge(s)"
        )
        lines.append(f"  %% {note}")
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        grouped[node_group(node)].append(node)
    origin = str(graph.get("origin_repo") or "")
    group_names = sorted(
        grouped,
        key=lambda name: (0 if name == origin else 1, 0 if name != SHARED_GROUP else 2, name),
    )
    ids: dict[str, str] = {}
    if not nodes:
        lines.append('  empty["no affected nodes"]')
        return "\n".join(lines)
    for group in group_names:
        subgraph_id = mermaid_id(group, prefix="sg")
        lines.append(f'  subgraph {subgraph_id}["{escape_mermaid_label(group)}"]')
        for node in grouped[group]:
            node_id = mermaid_id(str(node["id"]))
            ids[str(node["id"])] = node_id
            label = _node_label(node)
            lines.append(f'    {node_id}["{escape_mermaid_label(label)}"]')
        lines.append("  end")
    by_id = {str(node["id"]): node for node in nodes}
    for edge in edges:
        src = ids.get(str(edge.get("src")))
        dst = ids.get(str(edge.get("dst")))
        if not src or not dst:
            continue
        label = edge_kind_label(
            str(edge.get("kind") or ""),
            by_id.get(str(edge.get("src"))),
            by_id.get(str(edge.get("dst"))),
        )
        lines.append(f"  {src} -->|{escape_mermaid_label(label)}| {dst}")
    if graph.get("truncated"):
        omitted = graph.get("omitted") or {}
        note = (
            f"truncated: {omitted.get('nodes', 0)} more node(s), "
            f"{omitted.get('edges', 0)} more edge(s) omitted"
        )
        lines.append(f'  truncated_note["{escape_mermaid_label(note)}"]')
    return "\n".join(lines)


def render_html(graph: dict[str, Any], *, mermaid: str | None = None) -> str:
    """Return a self-contained HTML report. Mermaid is loaded from the jsDelivr CDN."""
    diagram = mermaid if mermaid is not None else render_mermaid(graph)
    title = html.escape(str(graph.get("title") or "CrossGraph diagram"))
    summary = html.escape(str(graph.get("summary") or ""))
    truncated = bool(graph.get("truncated"))
    omitted = graph.get("omitted") or {}
    truncation = ""
    if truncated:
        truncation = (
            '<p class="truncated">Diagram truncated to stay readable: omitted '
            f"{int(omitted.get('nodes') or 0)} node(s) and "
            f"{int(omitted.get('edges') or 0)} edge(s). "
            "Raise max-items or token-budget to include more.</p>"
        )
    node_rows = []
    for node in graph.get("nodes") or []:
        node_rows.append(
            "<tr>"
            f"<td>{html.escape(str(node.get('kind') or ''))}</td>"
            f"<td>{html.escape(str(node.get('name') or ''))}</td>"
            f"<td>{html.escape(node_group(node))}</td>"
            f"<td>{html.escape(str(node.get('path') or ''))}</td>"
            f"<td>{html.escape(str(node.get('id') or ''))}</td>"
            "</tr>"
        )
    by_id = {str(node.get("id")): node for node in graph.get("nodes") or []}
    edge_rows = []
    for edge in graph.get("edges") or []:
        src = by_id.get(str(edge.get("src"))) or {"id": edge.get("src")}
        dst = by_id.get(str(edge.get("dst"))) or {"id": edge.get("dst")}
        evidence = edge.get("evidence")
        if isinstance(evidence, list):
            evidence_text = summarize_evidence(evidence) or ""
        else:
            evidence_text = str(evidence or "")
        confidence = edge.get("confidence")
        confidence_text = f"{float(confidence):.2f}" if confidence is not None else ""
        edge_rows.append(
            "<tr>"
            f"<td>{html.escape(str(src.get('name') or src.get('id') or ''))}</td>"
            f"<td>{html.escape(edge_kind_label(str(edge.get('kind') or ''), src, dst))}</td>"
            f"<td>{html.escape(str(edge.get('kind') or ''))}</td>"
            f"<td>{html.escape(str(dst.get('name') or dst.get('id') or ''))}</td>"
            f"<td>{html.escape(confidence_text)}</td>"
            f"<td>{html.escape(str(edge.get('rule') or ''))}</td>"
            f"<td>{html.escape(evidence_text)}</td>"
            "</tr>"
        )
    repo_rows = []
    for item in graph.get("impacted_repos") or []:
        repo_rows.append(
            "<tr>"
            f"<td>{html.escape(str(item.get('repo') or ''))}</td>"
            f"<td>{html.escape(str(item.get('risk') or ''))}</td>"
            f"<td>{html.escape(str(item.get('distance') if item.get('distance') is not None else ''))}</td>"
            f"<td>{html.escape(', '.join(str(name) for name in item.get('boundaries') or []))}</td>"
            "</tr>"
        )
    mermaid_html = html.escape(diagram)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    body {{ font-family: sans-serif; margin: 1.5rem; color: #1b1b1b; }}
    h1, h2 {{ margin-bottom: 0.4rem; }}
    .truncated {{ background: #fff4d6; padding: 0.6rem 0.8rem; border-radius: 4px; }}
    table {{ border-collapse: collapse; width: 100%; margin: 0.8rem 0 1.4rem; }}
    th, td {{ border: 1px solid #d0d0d0; padding: 0.35rem 0.5rem; text-align: left; vertical-align: top; }}
    th {{ background: #f4f4f4; }}
    .mermaid {{ background: #fafafa; padding: 0.8rem; overflow: auto; }}
    .note {{ color: #555; font-size: 0.9rem; }}
    pre.source {{ white-space: pre-wrap; background: #f7f7f7; padding: 0.8rem; }}
  </style>
  <script src="{MERMAID_CDN}"></script>
</head>
<body>
  <h1>{title}</h1>
  <p>{summary}</p>
  {truncation}
  <h2>Affected subgraph</h2>
  <pre class="mermaid">{mermaid_html}</pre>
  <p class="note">The diagram is rendered by Mermaid loaded from the jsDelivr CDN
  ({html.escape(MERMAID_CDN)}). Open this file with network access to draw the flowchart.
  The tables and Mermaid source remain available offline.</p>
  <h2>Affected items</h2>
  <table>
    <thead><tr><th>Kind</th><th>Name</th><th>Repository</th><th>Path</th><th>ID</th></tr></thead>
    <tbody>
      {"".join(node_rows) or '<tr><td colspan="5">No affected items.</td></tr>'}
    </tbody>
  </table>
  <h2>Edges</h2>
  <table>
    <thead><tr><th>From</th><th>Label</th><th>Kind</th><th>To</th><th>Confidence</th><th>Rule</th><th>Evidence</th></tr></thead>
    <tbody>
      {"".join(edge_rows) or '<tr><td colspan="7">No edges.</td></tr>'}
    </tbody>
  </table>
  {"<h2>Impacted repositories</h2><table><thead><tr><th>Repository</th><th>Risk</th><th>Distance</th><th>Boundaries</th></tr></thead><tbody>" + "".join(repo_rows) + "</tbody></table>" if repo_rows else ""}
  <h2>Mermaid source</h2>
  <pre class="source">{mermaid_html}</pre>
</body>
</html>
"""


def export_graph(
    graph: dict[str, Any],
    *,
    fmt: str = "mermaid",
    max_items: int | None = None,
    token_budget: int | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    selected = select_diagram(
        graph,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=include_evidence,
    )
    mermaid = render_mermaid(selected)
    payload: dict[str, Any] = {
        "format": fmt,
        "title": selected.get("title"),
        "summary": selected.get("summary"),
        "mermaid": mermaid,
        "truncated": bool(selected.get("truncated")),
        "nodes": selected.get("nodes") or [],
        "edges": selected.get("edges") or [],
        "token_budget": selected.get("token_budget"),
        "max_items": selected.get("max_items"),
    }
    if selected.get("omitted"):
        payload["omitted"] = selected["omitted"]
        payload["hint"] = EXPORT_HINT
    if selected.get("error"):
        payload["error"] = selected["error"]
    if fmt == "html":
        payload["html"] = render_html(selected, mermaid=mermaid)
    payload["estimated_tokens"] = estimate_tokens(
        {
            key: payload[key]
            for key in ("format", "title", "summary", "mermaid", "truncated", "omitted")
            if key in payload
        }
    )
    return payload


def export_impact(
    store: GraphStore,
    impact: dict[str, Any],
    *,
    fmt: str = "mermaid",
    max_items: int | None = None,
    token_budget: int | None = None,
    include_evidence: bool = True,
) -> dict[str, Any]:
    return export_graph(
        collect_impact_graph(store, impact),
        fmt=fmt,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


def export_blast(
    blast: dict[str, Any],
    *,
    fmt: str = "mermaid",
    max_items: int | None = None,
    token_budget: int | None = None,
    include_evidence: bool = True,
) -> dict[str, Any]:
    return export_graph(
        collect_blast_graph(blast),
        fmt=fmt,
        max_items=max_items,
        token_budget=token_budget,
        include_evidence=include_evidence,
    )


def render_export_text(payload: dict[str, Any], fmt: str) -> str:
    if payload.get("error") and fmt != "json":
        return json.dumps({"error": payload["error"]}, indent=2)
    if fmt == "html":
        return str(payload.get("html") or "")
    if fmt == "mermaid":
        return str(payload.get("mermaid") or "")
    return json.dumps(payload, indent=2, default=str)


def mermaid_comment_block(mermaid: str, *, remaining_chars: int) -> str | None:
    """Return a fenced Mermaid section if it fits in the remaining comment budget."""
    body = mermaid.strip()
    if not body:
        return None
    block = "### Affected subgraph\n\n```mermaid\n" + body + "\n```\n"
    if len(block) + 1 > remaining_chars:
        return None
    return block


def _normalize_node(node: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "id": node.get("id"),
        "kind": str(node.get("kind") or ""),
        "name": node.get("name"),
        "repo": node.get("repo"),
        "path": node.get("path"),
        "repos": node.get("repos") or (node.get("extra") or {}).get("repos"),
        "extra": node.get("extra") if isinstance(node.get("extra"), dict) else {},
    }
    return payload


def _normalize_edge(edge: dict[str, Any], *, include_evidence: bool) -> dict[str, Any]:
    payload = {
        "src": edge.get("src"),
        "dst": edge.get("dst"),
        "kind": str(edge.get("kind") or ""),
    }
    payload.update(compact_evidence(edge, include_evidence=include_evidence))
    return payload


def _node_label(node: dict[str, Any]) -> str:
    name = str(node.get("name") or node.get("id") or "node")
    kind = str(node.get("kind") or "")
    if kind and kind not in {"file", "symbol"}:
        return f"{name} ({kind})"
    return name


def _node_sort_key(
    node: dict[str, Any],
    seeds: set[str],
    origin_repo: Any,
) -> tuple[int, int, int, str, str]:
    node_id = str(node.get("id") or "")
    return (
        0 if node_id in seeds else 1,
        KIND_RANK.get(str(node.get("kind") or ""), 5),
        0 if origin_repo and node_group(node) == origin_repo else 1,
        node_group(node),
        str(node.get("name") or ""),
    )


def _edge_sort_key(edge: dict[str, Any]) -> tuple[int, str]:
    kind = str(edge.get("kind") or "")
    local = 1 if kind in LOCAL_EDGE_KINDS else 0
    return (local, kind)


def _drop_index(nodes: list[dict[str, Any]], seeds: set[str]) -> int | None:
    for index in range(len(nodes) - 1, -1, -1):
        if str(nodes[index].get("id") or "") not in seeds:
            return index
    if len(nodes) > 1:
        return len(nodes) - 1
    return None
