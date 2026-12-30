"""Incremental cross-repo relink after a partial workspace scan."""

from __future__ import annotations

from dataclasses import dataclass, field

from crossgraph.linker import (
    _link_artifacts,
    _link_bpmn,
    _link_grpc,
    _link_http,
    _link_infra,
    _link_openapi,
    _link_rabbitmq,
    _link_schemas,
    _link_scip,
    _link_soap,
    _link_sql_tables,
    _resolve_inherits,
)
from crossgraph.models import Edge, Graph, Node, NodeKind, SymbolKind
from crossgraph.store import GraphStore, _is_linker_edge, load_graph

HTTP_KINDS = {NodeKind.HTTP_ENDPOINT, NodeKind.HTTP_CLIENT_CALL}
FAMILY_KINDS: dict[str, set[NodeKind]] = {
    "http": {NodeKind.HTTP_ENDPOINT, NodeKind.HTTP_CLIENT_CALL},
    "openapi": {NodeKind.HTTP_ENDPOINT},
    "rabbitmq": {NodeKind.RABBITMQ_QUEUE, NodeKind.RABBITMQ_EXCHANGE},
    "grpc": {NodeKind.GRPC_SERVICE, NodeKind.GRPC_METHOD},
    "infra": {NodeKind.K8S_SERVICE, NodeKind.INFRA_SERVICE, NodeKind.REPOSITORY},
    "bpmn": {
        NodeKind.BPMN_PROCESS,
        NodeKind.BPMN_TASK_TOPIC,
        NodeKind.BPMN_MESSAGE,
        NodeKind.DMN_DECISION,
    },
    "artifacts": {NodeKind.ARTIFACT},
    "soap": {NodeKind.SOAP_OPERATION},
    "schemas": {NodeKind.SCHEMA_TYPE},
    "scip": {NodeKind.SCIP_SYMBOL},
    "sql": {NodeKind.DB_TABLE},
    "inherits": {NodeKind.SYMBOL},
}
REWRITE_FAMILIES = {"grpc", "soap", "schemas", "scip", "sql"}


@dataclass
class FileBoundarySnapshot:
    repo: str
    path: str
    fingerprint: tuple[tuple[str, ...], ...]
    node_ids: set[str] = field(default_factory=set)
    kinds: set[str] = field(default_factory=set)
    http_calls: set[str] = field(default_factory=set)
    http_endpoints: set[str] = field(default_factory=set)


@dataclass
class RelinkPlan:
    families: set[str] = field(default_factory=set)
    dirty_http_calls: set[str] = field(default_factory=set)
    dirty_http_endpoints: set[str] = field(default_factory=set)
    rematch_all_http_calls: bool = False
    changed_files: list[tuple[str, str]] = field(default_factory=list)

    @property
    def needed(self) -> bool:
        return bool(self.families)


def snapshot_file_boundaries(store: GraphStore, repo: str, path: str) -> FileBoundarySnapshot:
    owned = [node for node in store.list_nodes(repo=repo) if node.path == path]
    nodes = [node for node in owned if node.kind != NodeKind.FILE]
    seen = {node.id for node in nodes}
    owned_ids = {node.id for node in owned}
    for edge in store.list_edges(hydrate=False):
        if edge.src not in owned_ids and edge.dst not in owned_ids:
            continue
        other_id = edge.dst if edge.src in owned_ids else edge.src
        if other_id in seen or other_id in owned_ids:
            continue
        other = store.get_node(other_id)
        if other is None or other.kind in {NodeKind.FILE, NodeKind.REPOSITORY}:
            continue
        nodes.append(other)
        seen.add(other.id)
    return _snapshot_from_nodes(repo, path, nodes)


def snapshot_graph_file(graph: Graph, repo: str, path: str) -> FileBoundarySnapshot:
    owned = [
        node
        for node in graph.nodes.values()
        if node.repo == repo and node.path == path
    ]
    nodes = [node for node in owned if node.kind != NodeKind.FILE]
    seen = {node.id for node in nodes}
    owned_ids = {node.id for node in owned}
    for edge in graph.edges.values():
        if edge.src not in owned_ids and edge.dst not in owned_ids:
            continue
        other_id = edge.dst if edge.src in owned_ids else edge.src
        if other_id in seen or other_id in owned_ids:
            continue
        other = graph.nodes.get(other_id)
        if other is None or other.kind in {NodeKind.FILE, NodeKind.REPOSITORY}:
            continue
        nodes.append(other)
        seen.add(other.id)
    return _snapshot_from_nodes(repo, path, nodes)


def build_relink_plan(
    before: list[FileBoundarySnapshot],
    after: list[FileBoundarySnapshot],
) -> RelinkPlan:
    plan = RelinkPlan()
    before_by_file = {(item.repo, item.path): item for item in before}
    after_by_file = {(item.repo, item.path): item for item in after}
    files = set(before_by_file) | set(after_by_file)
    for key in sorted(files):
        previous = before_by_file.get(key)
        current = after_by_file.get(key)
        plan.changed_files.append(key)
        kinds = set()
        if previous:
            kinds.update(previous.kinds)
            plan.dirty_http_calls.update(previous.http_calls)
            plan.dirty_http_endpoints.update(previous.http_endpoints)
        if current:
            kinds.update(current.kinds)
            plan.dirty_http_calls.update(current.http_calls)
            plan.dirty_http_endpoints.update(current.http_endpoints)
        if not kinds:
            continue
        if "inherits" in kinds:
            plan.families.add("inherits")
        for family, family_kinds in FAMILY_KINDS.items():
            if family == "inherits":
                continue
            if any(kind in {str(item) for item in family_kinds} for kind in kinds):
                plan.families.add(family)
        previous_endpoints = previous.http_endpoints if previous else set()
        current_endpoints = current.http_endpoints if current else set()
        if previous_endpoints or current_endpoints:
            # File-owned endpoints are deleted and rewritten, so every caller must be rematched.
            plan.rematch_all_http_calls = True
    if "http" in plan.families and plan.rematch_all_http_calls:
        plan.dirty_http_calls.clear()
    return plan


def apply_incremental_relink(store: GraphStore, plan: RelinkPlan) -> tuple[Graph, bool]:
    """Relink only dirty families. Returns the graph and whether nodes were rewritten."""
    graph = load_graph(store)
    if not plan.needed:
        return graph, False
    before_ids = set(graph.nodes)
    _strip_families(graph, plan)
    _run_families(graph, plan)
    rewritten = set(graph.nodes) != before_ids or bool(plan.families & REWRITE_FAMILIES)
    if rewritten:
        from crossgraph.evidence import annotate_graph

        annotate_graph(graph)
        store.replace_graph(graph)
        return graph, True
    store.replace_linker_edges(_linker_edges(graph), nodes=graph.nodes)
    return graph, False


def _snapshot_from_nodes(repo: str, path: str, nodes: list[Node]) -> FileBoundarySnapshot:
    items: list[tuple[str, ...]] = []
    snapshot = FileBoundarySnapshot(repo=repo, path=path, fingerprint=())
    for node in nodes:
        snapshot.node_ids.add(node.id)
        snapshot.kinds.add(str(node.kind))
        extra_path = str(node.extra.get("path") or "")
        extra_method = str(node.extra.get("method") or "")
        bases = ",".join(str(item) for item in (node.extra.get("bases") or []))
        items.append((node.id, str(node.kind), node.name, extra_path, extra_method, bases))
        if node.kind == NodeKind.HTTP_CLIENT_CALL:
            snapshot.http_calls.add(node.id)
        elif node.kind == NodeKind.HTTP_ENDPOINT:
            snapshot.http_endpoints.add(node.id)
        elif node.kind == NodeKind.SYMBOL and node.symbol_kind in {
            SymbolKind.CLASS,
            SymbolKind.INTERFACE,
        }:
            snapshot.kinds.add("inherits")
    snapshot.fingerprint = tuple(sorted(items))
    return snapshot


def _strip_families(graph: Graph, plan: RelinkPlan) -> None:
    remaining: dict[tuple[str, str, str, str], Edge] = {}
    for key, edge in graph.edges.items():
        row = {"kind": str(edge.kind), "extra": edge.extra}
        if not _is_linker_edge(row):
            remaining[key] = edge
            continue
        family = _edge_family(edge)
        if family not in plan.families:
            remaining[key] = edge
            continue
        if family == "http" and not plan.rematch_all_http_calls:
            touches_dirty = edge.src in plan.dirty_http_calls or edge.dst in plan.dirty_http_endpoints
            if edge.extra.get("caller") and edge.dst in plan.dirty_http_endpoints:
                touches_dirty = True
            if not touches_dirty:
                remaining[key] = edge
                continue
        continue
    graph.edges = remaining


def _run_families(graph: Graph, plan: RelinkPlan) -> None:
    if "inherits" in plan.families:
        _resolve_inherits(graph)
    if "sql" in plan.families:
        _link_sql_tables(graph)
    if "http" in plan.families:
        if plan.rematch_all_http_calls:
            _link_http(graph)
        else:
            _link_http(
                graph,
                dirty_calls=plan.dirty_http_calls,
                dirty_endpoints=plan.dirty_http_endpoints or None,
            )
    if "openapi" in plan.families:
        _link_openapi(graph)
    if "rabbitmq" in plan.families:
        _link_rabbitmq(graph)
    if "grpc" in plan.families:
        _link_grpc(graph)
    if "infra" in plan.families:
        _link_infra(graph)
    if "bpmn" in plan.families:
        _link_bpmn(graph)
    if "artifacts" in plan.families:
        _link_artifacts(graph)
    if "soap" in plan.families:
        _link_soap(graph)
    if "schemas" in plan.families:
        _link_schemas(graph)
    if "scip" in plan.families:
        _link_scip(graph)
    from crossgraph.evidence import annotate_graph

    annotate_graph(graph)


def _edge_family(edge: Edge) -> str | None:
    kind = str(edge.kind)
    mapping = {
        "HTTP_CALLS": "http",
        "OPENAPI_DEFINES": "openapi",
        "RABBITMQ_PUBLISHES": "rabbitmq",
        "INHERITS": "inherits",
        "DEPENDS_ON": "infra",
        "BPMN_DELEGATES_TO": "bpmn",
        "PROVIDES_ARTIFACT": "artifacts",
        "DEPENDS_ON_ARTIFACT": "artifacts",
        "IMPORTS_BOM": "artifacts",
        "SOAP_DEFINES": "soap",
        "SOAP_IMPLEMENTS": "soap",
        "SOAP_CALLS": "soap",
        "SCHEMA_DEFINES": "schemas",
        "SCHEMA_USES": "schemas",
    }
    return mapping.get(kind)


def _linker_edges(graph: Graph) -> list[Edge]:
    edges = []
    for edge in graph.edges.values():
        row = {"kind": str(edge.kind), "extra": edge.extra}
        if _is_linker_edge(row):
            edges.append(edge)
    return edges
