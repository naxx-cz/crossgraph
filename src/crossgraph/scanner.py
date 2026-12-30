"""Workspace scan orchestration."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from crossgraph.config import CrossGraphConfig, RepoConfig, load_config
from crossgraph.extract.pipeline import (
    extract_repository,
    extract_repository_file,
    list_indexable_files,
)
from crossgraph.incremental import detect_repo_changes
from crossgraph.linker import link_graph
from crossgraph.models import Graph
from crossgraph.relink import (
    apply_incremental_relink,
    build_relink_plan,
    snapshot_file_boundaries,
    snapshot_graph_file,
)
from crossgraph.scip.importer import import_configured_scip
from crossgraph.store import GraphStore, load_graph, open_store


@dataclass
class ScanStats:
    repos_scanned: int = 0
    files_added: int = 0
    files_modified: int = 0
    files_deleted: int = 0
    files_unchanged: int = 0
    duration_ms: int = 0
    incremental: bool = True
    repos: list[str] = field(default_factory=list)
    relink: str = "full"
    relink_families: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "repos_scanned": self.repos_scanned,
            "files_added": self.files_added,
            "files_modified": self.files_modified,
            "files_deleted": self.files_deleted,
            "files_unchanged": self.files_unchanged,
            "duration_ms": self.duration_ms,
            "incremental": self.incremental,
            "scanned_repos": list(self.repos),
            "relink": self.relink,
            "relink_families": list(self.relink_families),
        }


@dataclass
class ScanOutcome:
    graph: Graph
    store: GraphStore
    stats: ScanStats


def scan_workspace(
    config: CrossGraphConfig | None = None,
    *,
    config_path: Path | None = None,
    workspace: Path | None = None,
    db_url: str | None = None,
    full: bool = False,
    repos: list[str] | None = None,
) -> tuple[Graph, GraphStore]:
    outcome = reindex_workspace(
        config=config,
        config_path=config_path,
        workspace=workspace,
        db_url=db_url,
        full=full,
        repos=repos,
    )
    return outcome.graph, outcome.store


def reindex_workspace(
    config: CrossGraphConfig | None = None,
    *,
    config_path: Path | None = None,
    workspace: Path | None = None,
    db_url: str | None = None,
    full: bool = False,
    repos: list[str] | None = None,
    store: GraphStore | None = None,
) -> ScanOutcome:
    started = time.perf_counter()
    config = config or load_config(config_path=config_path, workspace=workspace)
    selected = _select_repos(config, repos)
    store = store or open_store(config.resolved_db_url(db_url), readonly=False)
    stats = ScanStats(incremental=not full, repos=[repo.name for repo in selected])

    existing_nodes = store.list_nodes()
    has_graph = bool(existing_nodes)
    if full and not repos:
        graph = Graph()
        for repo in selected:
            extract_repository(repo, graph, ignore=config.ignore)
        link_graph(graph)
        store.replace_graph(
            graph,
            meta=_scan_meta(config, stats),
        )
        store.clear_scan_state()
        for repo in selected:
            _persist_repo_hashes(store, repo, config.ignore)
        stats.repos_scanned = len(selected)
        stats.files_added = sum(len(list_indexable_files(repo, config.ignore)) for repo in selected)
        stats.duration_ms = int((time.perf_counter() - started) * 1000)
        stats.relink = "full"
        store.update_counts(_scan_meta(config, stats))
        graph = _ingest_configured_scip(store, config, selected, graph)
        return ScanOutcome(graph=graph, store=store, stats=stats)

    if not has_graph:
        graph = Graph()
        for repo in selected:
            extract_repository(repo, graph, ignore=config.ignore)
        link_graph(graph)
        store.replace_graph(graph, meta=_scan_meta(config, stats))
        store.clear_scan_state()
        for repo in selected:
            changes = detect_repo_changes(repo, ignore=config.ignore, full=True)
            stats.files_added += len(changes.added)
            _persist_repo_hashes(store, repo, config.ignore, changes=changes)
        stats.repos_scanned = len(selected)
        stats.incremental = not full
        stats.relink = "full"
        stats.duration_ms = int((time.perf_counter() - started) * 1000)
        store.update_counts(_scan_meta(config, stats))
        graph = _ingest_configured_scip(store, config, selected, graph)
        return ScanOutcome(graph=graph, store=store, stats=stats)

    mutated = False
    before_snapshots = []
    changed_files: list[tuple[str, str]] = []
    for repo in selected:
        repo_stats = _scan_repo_incremental(
            store,
            repo,
            ignore=config.ignore,
            full=full,
        )
        stats.files_added += repo_stats["added"]
        stats.files_modified += repo_stats["modified"]
        stats.files_deleted += repo_stats["deleted"]
        stats.files_unchanged += repo_stats["unchanged"]
        mutated = mutated or repo_stats["mutated"]
        stats.repos_scanned += 1
        before_snapshots.extend(repo_stats["before"])
        changed_files.extend(repo_stats["changed_files"])

    if mutated or full:
        store.gc_orphan_shared()
        graph = load_graph(store)
        after_snapshots = [
            snapshot_graph_file(graph, repo_name, path) for repo_name, path in changed_files
        ]
        plan = build_relink_plan(before_snapshots, after_snapshots)
        stats.relink_families = sorted(plan.families)
        if full:
            store.delete_linker_edges()
            graph = load_graph(store)
            _strip_linker_edges(graph)
            link_graph(graph)
            store.replace_graph(graph, meta=_scan_meta(config, stats))
            stats.relink = "full"
        elif plan.needed:
            graph, _rewritten = apply_incremental_relink(store, plan)
            stats.relink = "incremental"
        else:
            stats.relink = "skipped"
    else:
        graph = load_graph(store)
        stats.relink = "skipped"

    stats.duration_ms = int((time.perf_counter() - started) * 1000)
    store.update_counts(_scan_meta(config, stats))
    graph = _ingest_configured_scip(store, config, selected, graph)
    return ScanOutcome(graph=graph, store=store, stats=stats)


def _select_repos(config: CrossGraphConfig, repos: list[str] | None) -> list[RepoConfig]:
    if not repos:
        return list(config.repos)
    wanted = list(dict.fromkeys(repos))
    by_name = {repo.name: repo for repo in config.repos}
    missing = [name for name in wanted if name not in by_name]
    if missing:
        raise ValueError(f"Unknown repositories: {', '.join(missing)}")
    return [by_name[name] for name in wanted]


def _scan_repo_incremental(
    store: GraphStore,
    repo: RepoConfig,
    *,
    ignore: list[str] | None,
    full: bool,
) -> dict[str, Any]:
    state = store.get_repo_scan_state(repo.name)
    previous = store.get_file_hashes(repo.name)
    changes = detect_repo_changes(
        repo,
        ignore=ignore,
        previous_hashes=previous,
        last_commit_sha=(state or {}).get("last_commit_sha"),
        full=full or not previous,
    )
    mutated = bool(changes.added or changes.modified or changes.deleted or full or not previous)
    changed_paths = sorted(set(changes.added + changes.modified + changes.deleted))
    if full or not previous:
        changed_paths = sorted(
            {relative for _path, relative in list_indexable_files(repo, ignore)} | set(previous)
        )
    before = [snapshot_file_boundaries(store, repo.name, path) for path in changed_paths]
    if full or not previous:
        store.delete_repo_owned(repo.name)
        graph = Graph()
        extract_repository(repo, graph, ignore=ignore)
        store.upsert_graph(graph)
        added = len(changes.added) if previous else len(list_indexable_files(repo, ignore))
        deleted = len(changes.deleted)
        modified = 0
        unchanged = 0
        if previous and full:
            current = {relative for _path, relative in list_indexable_files(repo, ignore)}
            added = len(current - set(previous))
            deleted = len(set(previous) - current)
            modified = len(current & set(previous))
            unchanged = 0
    else:
        for path in changes.deleted + changes.modified:
            store.delete_file_owned(repo.name, path)
            store.delete_file_hash(repo.name, path)
        graph = Graph()
        files_by_rel = {relative: path for path, relative in list_indexable_files(repo, ignore)}
        extract_repository(repo, graph, ignore=ignore, files=[])
        for relative in changes.added + changes.modified:
            path = files_by_rel.get(relative)
            if path is None:
                continue
            extract_repository_file(repo, graph, path, relative)
        if graph.nodes:
            store.upsert_graph(graph)
        added = len(changes.added)
        modified = len(changes.modified)
        deleted = len(changes.deleted)
        unchanged = len(changes.unchanged)

    _persist_repo_hashes(store, repo, ignore, changes=changes)
    return {
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "unchanged": unchanged,
        "mutated": mutated,
        "before": before,
        "changed_files": [(repo.name, path) for path in changed_paths],
    }


def _persist_repo_hashes(
    store: GraphStore,
    repo: RepoConfig,
    ignore: list[str] | None,
    changes: Any | None = None,
) -> None:
    detected = changes or detect_repo_changes(repo, ignore=ignore, full=True)
    current_paths = set()
    for relative, (digest, mtime) in detected.hashes.items():
        current_paths.add(relative)
        store.upsert_file_hash(repo.name, relative, digest, mtime)
    for stale in set(store.get_file_hashes(repo.name)) - current_paths:
        store.delete_file_hash(repo.name, stale)
    store.upsert_repo_scan_state(
        repo.name,
        repo_path=str(repo.path),
        last_commit_sha=detected.head_sha,
        last_scanned_at=datetime.now(UTC).isoformat(),
    )


def _scan_meta(config: CrossGraphConfig, stats: ScanStats) -> dict[str, Any]:
    return {
        "workspace": str(config.workspace),
        "name": config.name,
        "repos": [repo.name for repo in config.repos],
        "scanned_at": datetime.now(UTC).isoformat(),
        "scan": stats.to_dict(),
    }


def _ingest_configured_scip(
    store: GraphStore,
    config: CrossGraphConfig,
    selected: list[RepoConfig],
    graph: Graph,
) -> Graph:
    imported = import_configured_scip(store, config, repos=[repo.name for repo in selected])
    if imported:
        return load_graph(store)
    return graph


def _strip_linker_edges(graph: Graph) -> None:
    from crossgraph.store import _is_linker_edge

    remaining = {}
    for key, edge in graph.edges.items():
        row = {"kind": str(edge.kind), "extra": edge.extra}
        if _is_linker_edge(row):
            continue
        remaining[key] = edge
    graph.edges = remaining
