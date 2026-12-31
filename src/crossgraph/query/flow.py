"""Explain end-to-end cross-repo execution flows."""

from __future__ import annotations

import hashlib
import re
from collections import deque
from typing import Any

from crossgraph.evidence import compact_evidence
from crossgraph.models import BOUNDARY_EDGES, SHARED_BOUNDARY_KINDS, Edge, EdgeKind, Node, NodeKind
from crossgraph.query.common import compact_node, node_repos
from crossgraph.store import GraphStore

# Stored edges whose destination is downstream of the source.
FORWARD_EDGES = {
    EdgeKind.HTTP_CALLS,
    EdgeKind.GRPC_CALLS,
    EdgeKind.GRAPHQL_CALLS,
    EdgeKind.SOAP_CALLS,
    EdgeKind.KAFKA_PRODUCES,
    EdgeKind.JMS_SENDS,
    EdgeKind.RABBITMQ_PUBLISHES,
    EdgeKind.NATS_PUBLISHES,
    EdgeKind.SQS_SENDS,
    EdgeKind.SNS_PUBLISHES,
    EdgeKind.SQL_WRITES,
    EdgeKind.SQL_DEFINES,
    EdgeKind.SCHEDULES,
    EdgeKind.REDIS_WRITES,
    EdgeKind.REDIS_PUBLISHES,
    EdgeKind.MONGO_WRITES,
    EdgeKind.ELASTICSEARCH_WRITES,
    EdgeKind.S3_WRITES,
    EdgeKind.BPMN_DEFINES,
    EdgeKind.BPMN_CALLS_PROCESS,
    EdgeKind.BPMN_DELEGATES_TO,
    EdgeKind.BPMN_PUBLISHES_TASK,
    EdgeKind.BPMN_STARTS_PROCESS,
    EdgeKind.BPMN_SENDS_MESSAGE,
    EdgeKind.DMN_DEFINES,
    EdgeKind.DMN_EVALUATES,
    EdgeKind.SCHEMA_DEFINES,
    EdgeKind.SCHEMA_USES,
    EdgeKind.OPENAPI_DEFINES,
    EdgeKind.GRPC_DEFINES,
    EdgeKind.GRPC_IMPLEMENTS,
    EdgeKind.GRAPHQL_DEFINES,
    EdgeKind.GRAPHQL_RESOLVES,
    EdgeKind.SOAP_DEFINES,
    EdgeKind.SOAP_IMPLEMENTS,
    EdgeKind.DEPENDS_ON,
    EdgeKind.DEPENDS_ON_ARTIFACT,
    EdgeKind.PROVIDES_ARTIFACT,
    EdgeKind.SCIP_DEFINES,
    EdgeKind.SCIP_REFERENCES,
    EdgeKind.SCIP_IMPLEMENTS,
    EdgeKind.CALLS,
    EdgeKind.DEFINES,
    EdgeKind.CONTAINS,
}

# Stored as consumer/reader -> boundary; execution flows boundary -> consumer/reader.
REVERSE_EDGES = {
    EdgeKind.KAFKA_CONSUMES,
    EdgeKind.JMS_CONSUMES,
    EdgeKind.RABBITMQ_CONSUMES,
    EdgeKind.NATS_CONSUMES,
    EdgeKind.SQS_CONSUMES,
    EdgeKind.REDIS_READS,
    EdgeKind.REDIS_SUBSCRIBES,
    EdgeKind.MONGO_READS,
    EdgeKind.ELASTICSEARCH_READS,
    EdgeKind.S3_READS,
    EdgeKind.SQL_READS,
    EdgeKind.BPMN_HANDLES_TASK,
    EdgeKind.BPMN_RECEIVES_MESSAGE,
}

HTTP_START_RE = re.compile(
    r"^(?P<method>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|ANY)\s+(?P<path>/\S+)$",
    re.IGNORECASE,
)
MERMAID_SAFE = re.compile(r"[^A-Za-z0-9_]")


def explain_flow(
    store: GraphStore,
    *,
    start: str,
    target: str | None = None,
    direction: str = "downstream",
    max_depth: int = 5,
    resolve,
) -> dict[str, Any]:
    direction = (direction or "downstream").lower()
    if direction not in {"downstream", "upstream", "both"}:
        return {"error": "direction must be 'downstream', 'upstream', or 'both'"}
    start_node = _resolve_flow_node(store, start, resolve)
    if start_node is None:
        return {"error": f"No node found for {start!r}"}
    target_node = _resolve_flow_node(store, target, resolve) if target else None
    if target and target_node is None:
        return {"error": f"No node found for {target!r}"}

    adjacency = _build_adjacency(store)
    if target_node is not None:
        path = _shortest_path(
            adjacency, start_node.id, target_node.id, direction=direction, max_depth=max_depth
        )
        hops = _hops_from_path(store, path)
        mode = "path"
    else:
        hops = _traverse(store, adjacency, start_node.id, direction=direction, max_depth=max_depth)
        mode = "traverse"

    repos = _repos_involved(store, start_node, hops)
    mermaid = _mermaid(hops, start_node)
    narrative = _narrative(start_node, hops, target_node, direction)
    return {
        "start": compact_node(start_node),
        "target": compact_node(target_node) if target_node else None,
        "direction": direction,
        "max_depth": max_depth,
        "mode": mode,
        "hops": hops,
        "repos_involved": repos,
        "mermaid": mermaid,
        "narrative": narrative,
    }


def _resolve_flow_node(store: GraphStore, value: str | None, resolve) -> Node | None:
    if not value:
        return None
    node = resolve(value)
    if node is not None:
        return node
    match = HTTP_START_RE.match(value.strip())
    if match:
        method = match.group("method").upper()
        path = match.group("path")
        candidates = []
        for endpoint in store.list_nodes(kind=NodeKind.HTTP_ENDPOINT):
            endpoint_method = str(endpoint.extra.get("method") or "").upper()
            endpoint_path = str(endpoint.extra.get("path") or "")
            if endpoint.name == f"{method} {path}" or (
                endpoint_method == method and endpoint_path == path
            ):
                candidates.append(endpoint)
        if candidates:
            return candidates[0]
        # Allow suffix matches such as POST /orders vs POST /api/orders.
        for endpoint in store.list_nodes(kind=NodeKind.HTTP_ENDPOINT):
            endpoint_method = str(endpoint.extra.get("method") or "").upper()
            endpoint_path = str(endpoint.extra.get("path") or "")
            if endpoint_method == method and (
                endpoint_path.endswith(path) or path.endswith(endpoint_path)
            ):
                return endpoint
    hits = store.search(value, limit=10)
    return hits[0] if hits else None


def _touches_repository(store: GraphStore, edge: Edge) -> bool:
    src = store.get_node(edge.src)
    dst = store.get_node(edge.dst)
    return bool(
        (src and src.kind == NodeKind.REPOSITORY) or (dst and dst.kind == NodeKind.REPOSITORY)
    )


def _build_adjacency(store: GraphStore) -> dict[str, list[tuple[str, Edge, str]]]:
    adjacency: dict[str, list[tuple[str, Edge, str]]] = {}
    for edge in store.list_edges():
        if edge.kind in {EdgeKind.CONTAINS, EdgeKind.DEFINES}:
            if _touches_repository(store, edge):
                continue
            # Local structure is bidirectional so a boundary can enter its implementing file.
            adjacency.setdefault(edge.src, []).append((edge.dst, edge, "local"))
            adjacency.setdefault(edge.dst, []).append((edge.src, edge, "local"))
            continue
        if edge.kind in FORWARD_EDGES or edge.kind == EdgeKind.CALLS:
            adjacency.setdefault(edge.src, []).append((edge.dst, edge, "forward"))
            adjacency.setdefault(edge.dst, []).append((edge.src, edge, "reverse"))
        elif edge.kind in REVERSE_EDGES:
            adjacency.setdefault(edge.dst, []).append((edge.src, edge, "forward"))
            adjacency.setdefault(edge.src, []).append((edge.dst, edge, "reverse"))
        elif edge.kind in BOUNDARY_EDGES:
            adjacency.setdefault(edge.src, []).append((edge.dst, edge, "forward"))
            adjacency.setdefault(edge.dst, []).append((edge.src, edge, "reverse"))
    _add_intra_repo_continuation(store, adjacency)
    return adjacency


OUTBOUND_RUNTIME_EDGES = {
    EdgeKind.KAFKA_PRODUCES,
    EdgeKind.JMS_SENDS,
    EdgeKind.RABBITMQ_PUBLISHES,
    EdgeKind.NATS_PUBLISHES,
    EdgeKind.SQS_SENDS,
    EdgeKind.SNS_PUBLISHES,
    EdgeKind.SQL_READS,
    EdgeKind.SQL_WRITES,
    EdgeKind.REDIS_READS,
    EdgeKind.REDIS_WRITES,
    EdgeKind.REDIS_PUBLISHES,
    EdgeKind.MONGO_READS,
    EdgeKind.MONGO_WRITES,
    EdgeKind.ELASTICSEARCH_READS,
    EdgeKind.ELASTICSEARCH_WRITES,
    EdgeKind.S3_READS,
    EdgeKind.S3_WRITES,
    EdgeKind.GRPC_CALLS,
    EdgeKind.GRAPHQL_CALLS,
    EdgeKind.SOAP_CALLS,
    EdgeKind.BPMN_STARTS_PROCESS,
}
SCHEMA_PATH_MARKERS = ("migration/", "migrations/", "changelog", "liquibase/", "schema.prisma")


def _add_intra_repo_continuation(
    store: GraphStore,
    adjacency: dict[str, list[tuple[str, Edge, str]]],
) -> None:
    """Connect same-repo nodes when static CALLS edges are missing.

    Extractors often attach Kafka, SQL, BPMN, and datastore edges to files rather
    than to the controller method that triggers them. Continuation lets a flow
    enter a service through HTTP and then leave through that service's runtime
    outbound boundaries. It does not wire every symbol to every owner in the repo.
    """
    nodes_by_repo: dict[str, list[Node]] = {}
    nodes_by_file: dict[tuple[str, str], list[Node]] = {}
    runtime_owners_by_repo: dict[str, set[str]] = {}
    runtime_owners_by_file: dict[tuple[str, str], set[str]] = {}
    for node in store.list_nodes():
        if not node.repo or node.kind == NodeKind.REPOSITORY:
            continue
        nodes_by_repo.setdefault(node.repo, []).append(node)
        if node.path:
            nodes_by_file.setdefault((node.repo, node.path), []).append(node)
        if not _is_runtime_owner(store, node):
            continue
        runtime_owners_by_repo.setdefault(node.repo, set()).add(node.id)
        if node.path:
            runtime_owners_by_file.setdefault((node.repo, node.path), set()).add(node.id)

    def stitch(src_id: str, dst_id: str, repo: str) -> None:
        if src_id == dst_id:
            return
        edge = Edge(
            src=src_id,
            dst=dst_id,
            kind=EdgeKind.CALLS,
            extra={"flow_edge": "INTRA_REPO", "repo": repo},
            confidence=0.55,
            rule="intra_repo_runtime_continuation",
        )
        adjacency.setdefault(src_id, []).append((dst_id, edge, "forward"))
        adjacency.setdefault(dst_id, []).append((src_id, edge, "reverse"))

    local_kinds = {
        NodeKind.FILE,
        NodeKind.SYMBOL,
        NodeKind.HTTP_ENDPOINT,
        NodeKind.HTTP_CLIENT_CALL,
    }
    for (repo, path), nodes in nodes_by_file.items():
        owners = runtime_owners_by_file.get((repo, path)) or set()
        if not owners:
            continue
        for node in nodes:
            if node.kind not in local_kinds or node.kind == NodeKind.HTTP_CLIENT_CALL:
                continue
            for owner_id in owners:
                owner = store.get_node(owner_id)
                if owner is not None and owner.kind == NodeKind.HTTP_CLIENT_CALL:
                    continue
                stitch(node.id, owner_id, repo)

    entry_kinds = {NodeKind.HTTP_ENDPOINT, NodeKind.FILE, NodeKind.SYMBOL}
    for repo, nodes in nodes_by_repo.items():
        owners = runtime_owners_by_repo.get(repo) or set()
        if not owners:
            continue
        entries = [
            node
            for node in nodes
            if node.kind == NodeKind.HTTP_ENDPOINT
            or (
                node.kind in entry_kinds
                and node.path
                and any(
                    other.kind == NodeKind.HTTP_ENDPOINT
                    for other in nodes_by_file.get((repo, node.path), [])
                )
            )
        ]
        for entry in entries:
            for owner_id in owners:
                owner = store.get_node(owner_id)
                if owner is None:
                    continue
                if owner.kind == NodeKind.HTTP_CLIENT_CALL and owner.path == entry.path:
                    stitch(entry.id, owner_id, repo)
                    continue
                if owner.path and entry.path and owner.path == entry.path:
                    continue
                stitch(entry.id, owner_id, repo)


def _is_runtime_owner(store: GraphStore, node: Node) -> bool:
    if node.kind == NodeKind.HTTP_CLIENT_CALL:
        return True
    if _is_schema_file(node):
        return False
    outgoing, _incoming = store.neighbors(node.id)
    return any(edge.kind in OUTBOUND_RUNTIME_EDGES for edge in outgoing)


def _is_schema_file(node: Node) -> bool:
    path = (node.path or "").replace("\\", "/").lower()
    if any(marker in path for marker in SCHEMA_PATH_MARKERS):
        return True
    return bool(node.extra.get("schema_tool"))


def _allowed(direction: str, sense: str) -> bool:
    if sense == "local" or direction == "both":
        return True
    if direction == "downstream":
        return sense == "forward"
    return sense == "reverse"


def _traverse(
    store: GraphStore,
    adjacency: dict[str, list[tuple[str, Edge, str]]],
    start_id: str,
    *,
    direction: str,
    max_depth: int,
) -> list[dict[str, Any]]:
    hops: list[dict[str, Any]] = []
    visited: set[str] = {start_id}
    queue: deque[tuple[str, int]] = deque([(start_id, 0)])
    step = 1
    while queue:
        node_id, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for nxt, edge, sense in adjacency.get(node_id, []):
            if not _allowed(direction, sense):
                continue
            if nxt in visited:
                continue
            visited.add(nxt)
            hop = _make_hop(store, step, node_id, nxt, edge)
            if hop is not None and _keep_hop(edge):
                hops.append(hop)
                step += 1
            queue.append((nxt, depth + 1))
    return hops


def _shortest_path(
    adjacency: dict[str, list[tuple[str, Edge, str]]],
    start_id: str,
    target_id: str,
    *,
    direction: str,
    max_depth: int,
) -> list[tuple[str, str, Edge]]:
    if start_id == target_id:
        return []
    parent: dict[str, tuple[str, Edge]] = {}
    visited: set[str] = {start_id}
    queue: deque[tuple[str, int]] = deque([(start_id, 0)])
    found = False
    while queue:
        node_id, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for nxt, edge, sense in adjacency.get(node_id, []):
            if not _allowed(direction, sense) or nxt in visited:
                continue
            visited.add(nxt)
            parent[nxt] = (node_id, edge)
            if nxt == target_id:
                found = True
                queue.clear()
                break
            queue.append((nxt, depth + 1))
    if not found:
        # Fall back to undirected search so agents still get a connecting path.
        return (
            _shortest_path(adjacency, start_id, target_id, direction="both", max_depth=max_depth)
            if direction != "both"
            else []
        )
    path: list[tuple[str, str, Edge]] = []
    cursor = target_id
    while cursor != start_id:
        prev, edge = parent[cursor]
        path.append((prev, cursor, edge))
        cursor = prev
    path.reverse()
    return path


def _hops_from_path(store: GraphStore, path: list[tuple[str, str, Edge]]) -> list[dict[str, Any]]:
    hops = []
    step = 1
    for src, dst, edge in path:
        hop = _make_hop(store, step, src, dst, edge)
        if hop is None:
            continue
        hops.append(hop)
        step += 1
    return hops


def _keep_hop(edge: Edge) -> bool:
    if isinstance(edge.extra, dict) and edge.extra.get("flow_edge"):
        return True
    return edge.kind in BOUNDARY_EDGES or edge.kind == EdgeKind.CALLS


def _make_hop(
    store: GraphStore,
    step: int,
    from_id: str,
    to_id: str,
    edge: Edge,
) -> dict[str, Any] | None:
    src = store.get_node(from_id)
    dst = store.get_node(to_id)
    if src is None or dst is None:
        return None
    boundary = _hop_boundary(src, dst, edge)
    line = edge.extra.get("line") if isinstance(edge.extra, dict) else None
    file_path = src.path or dst.path
    if not isinstance(line, int):
        line = src.start_line or dst.start_line
    from_repo = _display_repo(store, src)
    to_repo = _display_repo(store, dst)
    payload = {
        "step": step,
        "from_repo": from_repo,
        "from_node": src.name,
        "from_id": src.id,
        "edge_type": str(edge.extra.get("flow_edge") or edge.kind),
        "boundary_kind": str(boundary.kind) if boundary else None,
        "boundary": boundary.name if boundary else None,
        "to_repo": to_repo,
        "to_node": dst.name,
        "to_id": dst.id,
        "file": file_path,
        "line": line,
    }
    payload.update(compact_evidence(edge, include_evidence=True))
    summary = compact_evidence(edge, include_evidence=False).get("evidence")
    if summary:
        payload["evidence_summary"] = summary
    return payload


def _hop_boundary(src: Node, dst: Node, edge: Edge) -> Node | None:
    local = {NodeKind.FILE, NodeKind.SYMBOL, NodeKind.REPOSITORY}
    if dst.kind not in local:
        return dst
    if src.kind not in local:
        return src
    if edge.kind in BOUNDARY_EDGES:
        return dst if dst.kind not in {NodeKind.FILE, NodeKind.SYMBOL} else src
    return None


def _display_repo(store: GraphStore, node: Node) -> str | None:
    if node.kind in SHARED_BOUNDARY_KINDS and not node.repo:
        return None
    repos = node_repos(node)
    if repos:
        return sorted(repos)[0]
    if node.kind in SHARED_BOUNDARY_KINDS:
        return None
    outgoing, incoming = store.neighbors(node.id)
    found: set[str] = set()
    for edge in (*outgoing, *incoming):
        other = store.get_node(edge.dst if edge.src == node.id else edge.src)
        if other:
            found.update(node_repos(other))
    return sorted(found)[0] if found else None


def _repos_involved(store: GraphStore, start: Node, hops: list[dict[str, Any]]) -> list[str]:
    repos = set(node_repos(start))
    start_repo = _display_repo(store, start)
    if start_repo:
        repos.add(start_repo)
    for hop in hops:
        if hop.get("from_repo"):
            repos.add(str(hop["from_repo"]))
        if hop.get("to_repo"):
            repos.add(str(hop["to_repo"]))
        for key in ("from_id", "to_id"):
            node = store.get_node(str(hop.get(key) or ""))
            if node:
                repos.update(node_repos(node))
                displayed = _display_repo(store, node)
                if displayed:
                    repos.add(displayed)
    return sorted(repo for repo in repos if repo)


def _mermaid(hops: list[dict[str, Any]], start: Node) -> str:
    lines = ["flowchart LR"]
    if not hops:
        label = _label(start.repo, start.name)
        lines.append(f'  {_mid(start.id)}["{label}"]')
        return "\n".join(lines)
    seen: set[str] = set()
    for hop in hops:
        src_id = _mid(str(hop["from_id"]))
        dst_id = _mid(str(hop["to_id"]))
        if src_id not in seen:
            lines.append(f'  {src_id}["{_label(hop.get("from_repo"), hop.get("from_node"))}"]')
            seen.add(src_id)
        if dst_id not in seen:
            lines.append(f'  {dst_id}["{_label(hop.get("to_repo"), hop.get("to_node"))}"]')
            seen.add(dst_id)
        lines.append(f"  {src_id} -->|{hop['edge_type']}| {dst_id}")
    return "\n".join(lines)


def _narrative(
    start: Node,
    hops: list[dict[str, Any]],
    target: Node | None,
    direction: str,
) -> str:
    if not hops:
        if target:
            return (
                f"No {direction} path was found from {start.name} to {target.name} "
                "within the requested depth."
            )
        return f"No {direction} hops were found from {start.name}."
    parts = [f"Starting at {start.repo + ': ' if start.repo else ''}{start.name}."]
    for hop in hops:
        parts.append(
            f"Step {hop['step']}: {hop.get('from_repo') or 'shared'} {hop['from_node']} "
            f"-{hop['edge_type']}-> {hop.get('to_repo') or 'shared'} {hop['to_node']}"
            + (f" ({hop['file']}:{hop['line']})" if hop.get("file") else "")
            + "."
        )
    if target:
        parts.append(f"Reached target {target.name}.")
    return " ".join(parts)


def _label(repo: Any, name: Any) -> str:
    text = f"{repo}: {name}" if repo else str(name)
    return text.replace('"', "'")


def _mid(value: str) -> str:
    cleaned = MERMAID_SAFE.sub("_", value)
    if not cleaned or cleaned[0].isdigit():
        cleaned = "n_" + cleaned
    digest = hashlib.sha1(value.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
    return f"{cleaned[:60]}_{digest}"
