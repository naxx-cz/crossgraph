"""Diff-aware cross-repo impact analysis."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from crossgraph.models import BOUNDARY_EDGES, Edge, Node, NodeKind
from crossgraph.query.common import (
    compact_node,
    is_boundary_node,
    node_repos,
    normalize_path,
    path_matches,
    risk_for_kinds,
)
from crossgraph.query.diff import (
    FileDiff,
    changed_files_from_paths,
    git_diff_for_ref,
    parse_unified_diff,
    repo_disk_path,
)
from crossgraph.store import GraphStore


def impact_subgraph(
    store: GraphStore,
    impact: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return the affected nodes and edges for an impact-diff payload."""
    if impact.get("error"):
        return [], []
    seed_ids: set[str] = set()
    for node in impact.get("touched_nodes") or []:
        node_id = node.get("id")
        if node_id:
            seed_ids.add(str(node_id))
    for items in (impact.get("touched_boundaries") or {}).values():
        for item in items:
            node_id = item.get("id")
            if node_id:
                seed_ids.add(str(node_id))
    max_depth = int(impact.get("max_depth") or 3)
    _distances, nodes, edges = _blast_radius(store, seed_ids, max_depth=max_depth)
    return [node.to_dict() for node in nodes], [edge.to_dict() for edge in edges]


def impact_of_diff(
    store: GraphStore,
    *,
    repo: str,
    diff: str | None = None,
    changed_files: list[str] | None = None,
    git_ref: str | None = None,
    max_depth: int = 3,
) -> dict[str, Any]:
    if not repo:
        return {"error": "repo is required"}
    try:
        file_diffs, source = _resolve_file_diffs(
            store,
            repo=repo,
            diff=diff,
            changed_files=changed_files,
            git_ref=git_ref,
        )
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        return {"error": str(exc)}
    if not file_diffs:
        return {"error": "Provide diff, changed_files, or git_ref with at least one changed file"}

    changed_paths = {normalize_path(item.path) for item in file_diffs}
    hunks_by_path = {normalize_path(item.path): item.hunks for item in file_diffs}

    touched_nodes: list[dict[str, Any]] = []
    seed_ids: set[str] = set()
    for node in store.list_nodes(repo=repo):
        if not path_matches(node.path, changed_paths):
            continue
        overlap = _line_overlap(node, hunks_by_path)
        payload = compact_node(node)
        payload["line_overlap"] = overlap
        touched_nodes.append(payload)
        seed_ids.add(node.id)

    # Shared boundaries often have no repo/path; pick them up from incident edges.
    touched_boundaries: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_boundaries: set[str] = set()
    for node_id in list(seed_ids):
        node = store.get_node(node_id)
        if node is None:
            continue
        if is_boundary_node(node) and node.id not in seen_boundaries:
            seen_boundaries.add(node.id)
            touched_boundaries[str(node.kind)].append(
                {**compact_node(node), "line_overlap": _line_overlap(node, hunks_by_path)}
            )
        outgoing, incoming = store.neighbors(node_id)
        for edge in (*outgoing, *incoming):
            other_id = edge.dst if edge.src == node_id else edge.src
            other = store.get_node(other_id)
            if other is None or not is_boundary_node(other) or other.id in seen_boundaries:
                continue
            seen_boundaries.add(other.id)
            # Shared contracts become seeds; foreign client nodes stay one hop away.
            if other.repo in {None, repo} or other.kind != NodeKind.HTTP_CLIENT_CALL:
                seed_ids.add(other.id)
            overlap = _line_overlap(node, hunks_by_path) or _edge_line_overlap(edge, hunks_by_path, node.path)
            touched_boundaries[str(other.kind)].append({**compact_node(other), "line_overlap": overlap})

    distances, reached_nodes, reached_edges = _blast_radius(store, seed_ids, max_depth=max_depth)

    impacted: dict[str, dict[str, Any]] = {}

    def ensure_repo(repo_name: str, distance: int) -> dict[str, Any]:
        entry = impacted.setdefault(
            repo_name,
            {
                "repo": repo_name,
                "distance": distance,
                "files": set(),
                "boundaries": set(),
                "edge_types": set(),
                "kinds": set(),
            },
        )
        entry["distance"] = min(entry["distance"], distance)
        return entry

    for node in reached_nodes:
        distance = distances.get(node.id, max_depth)
        owned = set(node_repos(node))
        if owned:
            for repo_name in owned:
                entry = ensure_repo(repo_name, 0 if repo_name == repo else distance)
                if node.path and node.kind != NodeKind.REPOSITORY and not str(node.path).startswith("/"):
                    entry["files"].add(node.path)
                if is_boundary_node(node):
                    entry["boundaries"].add(node.name)
                    entry["kinds"].add(node.kind)
            continue
        if not is_boundary_node(node):
            continue
        outgoing, incoming = store.neighbors(node.id)
        for edge in (*outgoing, *incoming):
            other = store.get_node(edge.dst if edge.src == node.id else edge.src)
            if other is None:
                continue
            other_distance = distances.get(other.id, distance + 1)
            for repo_name in node_repos(other):
                entry = ensure_repo(repo_name, 0 if repo_name == repo else other_distance)
                if other.path and other.kind != NodeKind.REPOSITORY and not str(other.path).startswith("/"):
                    entry["files"].add(other.path)
                entry["boundaries"].add(node.name)
                entry["kinds"].add(node.kind)
                entry["edge_types"].add(str(edge.kind))

    for edge in reached_edges:
        src = store.get_node(edge.src)
        dst = store.get_node(edge.dst)
        for node in (src, dst):
            if node is None:
                continue
            related = set(node_repos(node))
            if not related and is_boundary_node(node):
                outgoing, incoming = store.neighbors(node.id)
                for item in (*outgoing, *incoming):
                    other = store.get_node(item.dst if item.src == node.id else item.src)
                    if other:
                        related.update(node_repos(other))
            for repo_name in related:
                if repo_name in impacted:
                    impacted[repo_name]["edge_types"].add(str(edge.kind))
                    if is_boundary_node(node):
                        impacted[repo_name]["kinds"].add(node.kind)
                        impacted[repo_name]["boundaries"].add(node.name)

    origin_kinds = {NodeKind(kind) for kind in touched_boundaries}
    ensure_repo(repo, 0)
    impacted_repos = []
    for repo_name, entry in sorted(impacted.items()):
        kinds = set(entry["kinds"]) or origin_kinds
        if repo_name == repo:
            risk = risk_for_kinds(origin_kinds) if origin_kinds else "low"
        else:
            risk = risk_for_kinds(kinds)
        impacted_repos.append(
            {
                "repo": repo_name,
                "distance": 0 if repo_name == repo else entry["distance"],
                "files": sorted(entry["files"]),
                "boundaries": sorted(entry["boundaries"]),
                "edge_types": sorted(entry["edge_types"]),
                "risk": risk,
            }
        )

    recommended = _recommended_checks(repo, touched_boundaries, impacted_repos)
    summary = _summary(repo, file_diffs, touched_boundaries, impacted_repos, source)
    return {
        "repo": repo,
        "source": source,
        "max_depth": max_depth,
        "changed_files": [
            {
                "path": item.path,
                "deleted": item.deleted,
                "added": item.added,
                "hunks": [
                    {
                        "old_start": hunk.old_start,
                        "old_count": hunk.old_count,
                        "new_start": hunk.new_start,
                        "new_count": hunk.new_count,
                    }
                    for hunk in item.hunks
                ],
            }
            for item in file_diffs
        ],
        "touched_nodes": touched_nodes,
        "touched_boundaries": dict(touched_boundaries),
        "impacted_repos": impacted_repos,
        "recommended_checks": recommended,
        "summary": summary,
    }


def _resolve_file_diffs(
    store: GraphStore,
    *,
    repo: str,
    diff: str | None,
    changed_files: list[str] | None,
    git_ref: str | None,
) -> tuple[list[FileDiff], str]:
    if diff:
        return parse_unified_diff(diff), "diff"
    if changed_files:
        return changed_files_from_paths(changed_files), "changed_files"
    if git_ref:
        repo_path = repo_disk_path(store, repo)
        if repo_path is None:
            raise ValueError(f"No on-disk path recorded for repository {repo!r}")
        raw = git_diff_for_ref(repo_path, git_ref)
        return parse_unified_diff(raw), "git_ref"
    raise ValueError("Provide diff, changed_files, or git_ref")


def _line_overlap(node: Node, hunks_by_path: dict[str, list]) -> bool:
    if not node.path:
        return False
    normalized = normalize_path(node.path)
    hunks = hunks_by_path.get(normalized)
    if hunks is None:
        for path, ranges in hunks_by_path.items():
            if normalized.endswith("/" + path) or path.endswith("/" + normalized):
                hunks = ranges
                break
    if not hunks:
        return False
    return any(hunk.overlaps(node.start_line, node.end_line) for hunk in hunks)


def _edge_line_overlap(edge: Edge, hunks_by_path: dict[str, list], path: str | None) -> bool:
    line = edge.extra.get("line") if isinstance(edge.extra, dict) else None
    if not isinstance(line, int) or not path:
        return False
    normalized = normalize_path(path)
    hunks = hunks_by_path.get(normalized) or []
    return any(hunk.overlaps(line, line) for hunk in hunks)


def _blast_radius(
    store: GraphStore,
    seed_ids: set[str],
    *,
    max_depth: int,
) -> tuple[dict[str, int], list[Node], list[Edge]]:
    distances: dict[str, int] = {}
    collected_edges: dict[tuple[str, str, str], Edge] = {}
    queue: deque[tuple[str, int]] = deque((node_id, 0) for node_id in seed_ids)
    while queue:
        node_id, dist = queue.popleft()
        if node_id in distances or dist > max_depth:
            continue
        distances[node_id] = dist
        outgoing, incoming = store.neighbors(node_id)
        for edge in (*outgoing, *incoming):
            if edge.kind not in BOUNDARY_EDGES and str(edge.kind) not in {"CONTAINS", "DEFINES", "CALLS"}:
                continue
            src_node = store.get_node(edge.src)
            dst_node = store.get_node(edge.dst)
            if (src_node and src_node.kind == NodeKind.REPOSITORY) or (
                dst_node and dst_node.kind == NodeKind.REPOSITORY
            ):
                continue
            collected_edges[(edge.src, edge.dst, str(edge.kind))] = edge
            nxt = edge.dst if edge.src == node_id else edge.src
            if nxt not in distances:
                queue.append((nxt, dist + 1))
    nodes = []
    for node_id in distances:
        node = store.get_node(node_id)
        if node:
            nodes.append(node)
    return distances, nodes, list(collected_edges.values())


def _recommended_checks(
    origin_repo: str,
    touched_boundaries: dict[str, list[dict[str, Any]]],
    impacted_repos: list[dict[str, Any]],
) -> list[str]:
    checks: list[str] = []
    for kind, items in sorted(touched_boundaries.items()):
        names = ", ".join(sorted({item["name"] for item in items})[:6])
        if not names:
            continue
        checks.append(f"Verify {kind} contract(s) {names} after changes in {origin_repo}")
    for item in impacted_repos:
        if item["repo"] == origin_repo:
            continue
        checks.append(
            f"Re-test {item['repo']} (risk={item['risk']}, hop={item['distance']}) "
            f"for boundaries {', '.join(item['boundaries'][:6]) or 'internal callers'}"
        )
    return checks[:20]


def _summary(
    repo: str,
    file_diffs: list[FileDiff],
    touched_boundaries: dict[str, list[dict[str, Any]]],
    impacted_repos: list[dict[str, Any]],
    source: str,
) -> str:
    files = ", ".join(item.path for item in file_diffs[:8])
    boundary_bits = []
    for kind, items in sorted(touched_boundaries.items()):
        names = ", ".join(sorted({entry["name"] for entry in items})[:4])
        boundary_bits.append(f"{kind}: {names}")
    downstream = [item for item in impacted_repos if item["repo"] != repo]
    high = [item["repo"] for item in downstream if item["risk"] == "high"]
    medium = [item["repo"] for item in downstream if item["risk"] == "medium"]
    parts = [
        f"Change in {repo} ({source}) touches {len(file_diffs)} file(s): {files}.",
    ]
    if boundary_bits:
        parts.append("Touched boundaries: " + "; ".join(boundary_bits) + ".")
    else:
        parts.append("No shared boundaries were found in the changed files.")
    if downstream:
        parts.append(
            "Downstream impact reaches "
            + ", ".join(item["repo"] for item in downstream)
            + "."
        )
    if high:
        parts.append("High-risk repos: " + ", ".join(high) + ".")
    elif medium:
        parts.append("Medium-risk repos: " + ", ".join(medium) + ".")
    return " ".join(parts)
