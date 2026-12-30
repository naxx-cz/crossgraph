"""Read-only graph browsing helpers for the HTTP JSON API and web UI."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from crossgraph.config import CrossGraphConfig
from crossgraph.models import BOUNDARY_EDGES, Node, NodeKind
from crossgraph.query.common import BOUNDARY_NODE_KINDS, compact_node, node_repos
from crossgraph.query.service import QueryService
from crossgraph.store import GraphStore

SHARED_REPO = "shared"


def list_repos_overview(
    queries: QueryService,
    config: CrossGraphConfig | None = None,
) -> dict[str, Any]:
    """Return configured and indexed repositories with scan metadata and counts."""
    store = queries.store
    indexed = {item["name"]: item for item in queries.list_repos()}
    scan_states = {row["repo_name"]: row for row in store.list_repo_scan_states()}
    configured = list(config.repos) if config is not None else []
    names: list[str] = []
    seen: set[str] = set()
    for repo in configured:
        names.append(repo.name)
        seen.add(repo.name)
    for name in indexed:
        if name not in seen:
            names.append(name)
            seen.add(name)
    for name in scan_states:
        if name not in seen:
            names.append(name)
            seen.add(name)

    membership = _repo_membership(store)
    nodes = store.list_nodes()
    edges = store.list_edges(hydrate=False)
    nodes_by_repo: dict[str, list[Node]] = defaultdict(list)
    for node in nodes:
        for repo_name in membership.get(node.id) or ({node.repo} if node.repo else set()):
            if repo_name:
                nodes_by_repo[repo_name].append(node)

    repos = []
    for name in names:
        indexed_row = indexed.get(name) or {}
        scan = scan_states.get(name) or {}
        configured_repo = next((item for item in configured if item.name == name), None)
        repo_nodes = nodes_by_repo.get(name) or []
        repo_node_ids = {node.id for node in repo_nodes}
        file_count = sum(1 for node in repo_nodes if node.kind == NodeKind.FILE)
        symbol_count = sum(1 for node in repo_nodes if node.kind == NodeKind.SYMBOL)
        edge_count = sum(1 for edge in edges if edge.src in repo_node_ids or edge.dst in repo_node_ids)
        languages = sorted({node.language for node in repo_nodes if node.language})
        frameworks = sorted(
            {
                str(node.extra.get("framework"))
                for node in repo_nodes
                if isinstance(node.extra, dict) and node.extra.get("framework")
            }
        )
        boundary_kinds = sorted(
            {str(node.kind) for node in repo_nodes if node.kind in BOUNDARY_NODE_KINDS}
        )
        path = None
        if configured_repo is not None:
            path = str(configured_repo.path)
        elif scan.get("repo_path"):
            path = str(scan["repo_path"])
        elif indexed_row.get("path"):
            path = str(indexed_row["path"])
        repos.append(
            {
                "name": name,
                "id": indexed_row.get("id") or f"repo:{name}",
                "path": path,
                "configured": configured_repo is not None,
                "indexed": name in indexed,
                "last_commit_sha": scan.get("last_commit_sha"),
                "last_scanned_at": scan.get("last_scanned_at"),
                "file_count": indexed_row.get("file_count", file_count),
                "symbol_count": indexed_row.get("symbol_count", symbol_count),
                "node_count": len(repo_nodes),
                "edge_count": edge_count,
                "languages": languages,
                "frameworks": frameworks,
                "technologies": sorted(set(languages) | set(frameworks)),
                "boundary_kinds": boundary_kinds,
            }
        )
    meta = store.meta()
    return {
        "workspace": str(config.workspace) if config is not None else meta.get("workspace"),
        "name": config.name if config is not None else meta.get("name"),
        "scanned_at": meta.get("scanned_at"),
        "repos": repos,
    }


def repo_detail(
    queries: QueryService,
    name: str,
    config: CrossGraphConfig | None = None,
) -> dict[str, Any]:
    overview = list_repos_overview(queries, config)
    match = next((item for item in overview["repos"] if item["name"] == name), None)
    if match is None:
        return {"error": f"No repository found for {name!r}"}
    store = queries.store
    membership = _repo_membership(store)
    nodes = [node for node in store.list_nodes() if name in (membership.get(node.id) or set())]
    boundaries = []
    for node in nodes:
        if node.kind not in BOUNDARY_NODE_KINDS:
            continue
        outgoing, incoming = store.neighbors(node.id)
        cross_links = []
        for edge in (*outgoing, *incoming):
            other_id = edge.dst if edge.src == node.id else edge.src
            other_repos = membership.get(other_id) or set()
            if other_repos - {name}:
                other = store.get_node(other_id)
                cross_links.append(
                    {
                        "direction": "outgoing" if edge.src == node.id else "incoming",
                        "edge": _edge_payload(edge, store),
                        "other": compact_node(other) if other else {"id": other_id},
                        "other_repos": sorted(other_repos),
                    }
                )
        boundaries.append(
            {
                **compact_node(node),
                "repos": sorted(membership.get(node.id) or []),
                "cross_repo_links": cross_links,
            }
        )
    graph = dependency_graph(queries, repo=name)
    return {
        **match,
        "boundaries": boundaries,
        "graph": graph,
    }


def dependency_graph(queries: QueryService, *, repo: str | None = None) -> dict[str, Any]:
    """Return a repo-level graph, or a boundary drill-down for one repository."""
    if repo:
        return _repo_boundary_graph(queries.store, repo)
    return _workspace_repo_graph(queries.store)


def node_detail(queries: QueryService, name_or_id: str) -> dict[str, Any]:
    context = queries.get_symbol_context(name_or_id)
    if context.get("error"):
        return context
    store = queries.store
    membership = _repo_membership(store)
    node = context["node"]
    incoming = [_enriched_edge(edge, store, direction="incoming") for edge in context["incoming"]]
    outgoing = [_enriched_edge(edge, store, direction="outgoing") for edge in context["outgoing"]]
    return {
        "node": node,
        "file": context.get("file"),
        "repos": sorted(membership.get(node["id"]) or node_repos_from_dict(node)),
        "incoming": incoming,
        "outgoing": outgoing,
        "neighbors": context.get("neighbors") or [],
    }


def search_nodes(
    queries: QueryService,
    query: str,
    *,
    kind: str | None = None,
    repo: str | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    results = queries.search_symbols(query, kind=kind, repo=repo, limit=limit)
    return {"query": query, "kind": kind, "repo": repo, "results": results}


def blast_radius_payload(
    queries: QueryService,
    name_or_id: str,
    *,
    depth: int = 5,
) -> dict[str, Any]:
    return queries.blast_radius(name_or_id, depth=depth)


def _workspace_repo_graph(store: GraphStore) -> dict[str, Any]:
    membership = _repo_membership(store)
    repo_nodes = store.list_nodes(kind=NodeKind.REPOSITORY)
    nodes = [
        {
            "id": node.name,
            "kind": "repository",
            "name": node.name,
            "label": node.name,
            "repo": node.name,
            "path": node.path,
        }
        for node in repo_nodes
    ]
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    nodes_by_id = {node.id: node for node in store.list_nodes()}
    for edge in store.list_edges():
        if edge.kind not in BOUNDARY_EDGES:
            continue
        src_repos = membership.get(edge.src) or set()
        dst_repos = membership.get(edge.dst) or set()
        src_node = nodes_by_id.get(edge.src)
        dst_node = nodes_by_id.get(edge.dst)
        label = _edge_label(edge, src_node, dst_node)
        for src_repo in src_repos:
            for dst_repo in dst_repos:
                if not src_repo or not dst_repo or src_repo == dst_repo:
                    continue
                key = (src_repo, dst_repo)
                item = grouped.setdefault(
                    key,
                    {
                        "id": f"{src_repo}->{dst_repo}",
                        "src": src_repo,
                        "dst": dst_repo,
                        "kinds": set(),
                        "labels": set(),
                        "edge_count": 0,
                        "confidence_min": None,
                        "boundaries": [],
                    },
                )
                item["kinds"].add(str(edge.kind))
                item["labels"].add(label)
                item["edge_count"] += 1
                if edge.confidence is not None:
                    current = item["confidence_min"]
                    item["confidence_min"] = (
                        edge.confidence if current is None else min(current, edge.confidence)
                    )
                boundary = _boundary_summary(src_node, dst_node)
                if boundary and boundary not in item["boundaries"]:
                    item["boundaries"].append(boundary)
    edges = []
    for item in grouped.values():
        edges.append(
            {
                "id": item["id"],
                "src": item["src"],
                "dst": item["dst"],
                "kinds": sorted(item["kinds"]),
                "labels": sorted(item["labels"]),
                "label": ", ".join(sorted(item["labels"])),
                "edge_count": item["edge_count"],
                "confidence": item["confidence_min"],
                "boundaries": item["boundaries"][:12],
            }
        )
    edges.sort(key=lambda item: (item["src"], item["dst"]))
    return {"level": "repo", "repo": None, "nodes": nodes, "edges": edges}


def _repo_boundary_graph(store: GraphStore, repo: str) -> dict[str, Any]:
    membership = _repo_membership(store)
    nodes_by_id = {node.id: node for node in store.list_nodes()}
    selected: dict[str, Node] = {}
    for node in nodes_by_id.values():
        if node.kind not in BOUNDARY_NODE_KINDS:
            continue
        if repo in (membership.get(node.id) or set()):
            selected[node.id] = node
    extra_ids: set[str] = set()
    collected_edges = []
    for edge in store.list_edges():
        if edge.kind not in BOUNDARY_EDGES:
            continue
        if edge.src not in selected and edge.dst not in selected:
            continue
        collected_edges.append(edge)
        for node_id in (edge.src, edge.dst):
            if node_id in selected:
                continue
            other = nodes_by_id.get(node_id)
            if other is None:
                continue
            if other.kind in BOUNDARY_NODE_KINDS or other.repo:
                extra_ids.add(node_id)
    for node_id in extra_ids:
        node = nodes_by_id.get(node_id)
        if node is not None:
            selected[node.id] = node
    nodes = []
    for node in selected.values():
        payload = compact_node(node)
        payload["label"] = node.name
        payload["repos"] = sorted(membership.get(node.id) or [])
        payload["group"] = node.repo or (payload["repos"][0] if payload["repos"] else SHARED_REPO)
        nodes.append(payload)
    nodes.sort(key=lambda item: (str(item.get("group") or ""), str(item.get("kind") or ""), str(item.get("name") or "")))
    edges = []
    selected_ids = {node["id"] for node in nodes}
    for edge in collected_edges:
        if edge.src not in selected_ids or edge.dst not in selected_ids:
            continue
        src = nodes_by_id.get(edge.src)
        dst = nodes_by_id.get(edge.dst)
        edges.append(
            {
                **_edge_payload(edge, store),
                "label": _edge_label(edge, src, dst),
            }
        )
    return {"level": "boundary", "repo": repo, "nodes": nodes, "edges": edges}


def _repo_membership(store: GraphStore) -> dict[str, set[str]]:
    nodes = store.list_nodes()
    membership: dict[str, set[str]] = {node.id: set(node_repos(node)) for node in nodes}
    for node in nodes:
        extra = node.extra if isinstance(node.extra, dict) else {}
        for key in ("providers",):
            values = extra.get(key) or []
            if isinstance(values, list):
                membership[node.id].update(str(item) for item in values if item)
        defined_in = extra.get("defined_in")
        if defined_in:
            membership[node.id].add(str(defined_in))
        for key in ("client_repo", "server_repo"):
            value = extra.get(key)
            if value:
                membership[node.id].add(str(value))
    nodes_by_id = {node.id: node for node in nodes}
    for edge in store.list_edges(hydrate=False):
        src = nodes_by_id.get(edge.src)
        dst = nodes_by_id.get(edge.dst)
        if src is None or dst is None:
            continue
        src_repos = set(membership.get(src.id) or [])
        dst_repos = set(membership.get(dst.id) or [])
        if src.repo:
            src_repos.add(src.repo)
        if dst.repo:
            dst_repos.add(dst.repo)
        if edge.kind in BOUNDARY_EDGES:
            if not membership[dst.id] and src_repos:
                membership[dst.id].update(src_repos)
            if not membership[src.id] and dst_repos:
                membership[src.id].update(dst_repos)
            membership[src.id].update(src_repos)
            membership[dst.id].update(dst_repos)
            if not src.repo and src.kind in BOUNDARY_NODE_KINDS:
                membership[src.id].update(dst_repos)
            if not dst.repo and dst.kind in BOUNDARY_NODE_KINDS:
                membership[dst.id].update(src_repos)
    # Shared boundaries pick up every repo that touches them.
    for edge in store.list_edges(hydrate=False):
        if edge.kind not in BOUNDARY_EDGES:
            continue
        src = nodes_by_id.get(edge.src)
        dst = nodes_by_id.get(edge.dst)
        if src is None or dst is None:
            continue
        if dst.kind in BOUNDARY_NODE_KINDS and not dst.repo:
            membership[dst.id].update(membership.get(src.id) or [])
            if src.repo:
                membership[dst.id].add(src.repo)
        if src.kind in BOUNDARY_NODE_KINDS and not src.repo:
            membership[src.id].update(membership.get(dst.id) or [])
            if dst.repo:
                membership[src.id].add(dst.repo)
    return membership


def _edge_payload(edge: Any, store: GraphStore) -> dict[str, Any]:
    payload = edge.to_dict() if hasattr(edge, "to_dict") else dict(edge)
    src = store.get_node(str(payload.get("src")))
    dst = store.get_node(str(payload.get("dst")))
    payload["src_node"] = compact_node(src) if src else {"id": payload.get("src")}
    payload["dst_node"] = compact_node(dst) if dst else {"id": payload.get("dst")}
    return payload


def _enriched_edge(edge: dict[str, Any], store: GraphStore, *, direction: str) -> dict[str, Any]:
    other_id = edge["dst"] if direction == "outgoing" else edge["src"]
    other = store.get_node(str(other_id))
    return {
        **edge,
        "direction": direction,
        "other": compact_node(other) if other else {"id": other_id},
    }


def _boundary_summary(src: Node | None, dst: Node | None) -> dict[str, Any] | None:
    for node in (dst, src):
        if node is not None and node.kind in BOUNDARY_NODE_KINDS:
            return {"id": node.id, "kind": str(node.kind), "name": node.name}
    return None


def _edge_label(edge: Any, src: Node | None, dst: Node | None) -> str:
    from crossgraph.diagram import edge_kind_label

    return edge_kind_label(
        str(edge.kind),
        src.to_dict() if src else None,
        dst.to_dict() if dst else None,
    )


def node_repos_from_dict(node: dict[str, Any]) -> set[str]:
    repos: set[str] = set()
    if node.get("repo"):
        repos.add(str(node["repo"]))
    extra = node.get("extra") if isinstance(node.get("extra"), dict) else {}
    for item in extra.get("repos") or []:
        if item:
            repos.add(str(item))
    return repos
