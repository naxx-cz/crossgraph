"""Import SCIP indexes into the CrossGraph store as shared symbol nodes."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from crossgraph.config import CrossGraphConfig
from crossgraph.ids import file_id, repo_id, scip_symbol_id
from crossgraph.models import Edge, EdgeKind, Graph, Node, NodeKind
from crossgraph.scip.reader import (
    ParsedSymbol,
    ScipIndex,
    ScipOccurrence,
    ScipSymbolInformation,
    display_name_for,
    kind_name,
    parse_scip_file,
    parse_symbol,
)
from crossgraph.store import GraphStore, load_graph


@dataclass
class ScipImportResult:
    repo: str
    path: str
    documents: int = 0
    symbols: int = 0
    definitions: int = 0
    references: int = 0
    implementations: int = 0
    skipped_local: int = 0
    tool_name: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "path": self.path,
            "documents": self.documents,
            "symbols": self.symbols,
            "definitions": self.definitions,
            "references": self.references,
            "implementations": self.implementations,
            "skipped_local": self.skipped_local,
            "tool_name": self.tool_name,
            **self.extra,
        }


def import_scip_repo(
    store: GraphStore,
    *,
    repo_name: str,
    index_path: Path | str,
    repo_path: Path | str | None = None,
) -> ScipImportResult:
    """Replace one repository's SCIP nodes and edges from a ``.scip`` index."""
    path = Path(index_path)
    if not path.is_file():
        raise FileNotFoundError(f"SCIP index not found: {path}")
    index = parse_scip_file(path)
    store.delete_scip_for_repo(repo_name)
    graph = load_graph(store)
    result = _apply_index(
        graph,
        index,
        repo_name=repo_name,
        repo_path=Path(repo_path) if repo_path else None,
        index_path=path,
    )
    store.replace_graph(graph, meta=store.meta())
    store.update_counts()
    return result


def import_scip_path(
    store: GraphStore,
    path: Path | str,
    *,
    repo_name: str | None = None,
    config: CrossGraphConfig | None = None,
) -> list[ScipImportResult]:
    """Import a ``.scip`` file or a directory of ``<repo>.scip`` indexes."""
    target = Path(path)
    if target.is_dir():
        return _import_directory(store, target, repo_name=repo_name, config=config)
    if not repo_name:
        raise ValueError("--repo is required when importing a single .scip file")
    repo_path = _repo_path(config, repo_name)
    return [import_scip_repo(store, repo_name=repo_name, index_path=target, repo_path=repo_path)]


def import_configured_scip(
    store: GraphStore,
    config: CrossGraphConfig,
    *,
    repos: list[str] | None = None,
) -> list[ScipImportResult]:
    """Import every configured ``scip_index`` for the selected repositories."""
    selected = set(repos) if repos else None
    results: list[ScipImportResult] = []
    for repo in config.repos:
        if selected is not None and repo.name not in selected:
            continue
        if repo.scip_index is None:
            continue
        index_path = repo.scip_index
        if not index_path.is_file():
            continue
        results.append(
            import_scip_repo(
                store,
                repo_name=repo.name,
                index_path=index_path,
                repo_path=repo.path,
            )
        )
    return results


def _import_directory(
    store: GraphStore,
    directory: Path,
    *,
    repo_name: str | None,
    config: CrossGraphConfig | None,
) -> list[ScipImportResult]:
    indexes = sorted(path for path in directory.iterdir() if path.suffix == ".scip" and path.is_file())
    if not indexes:
        raise FileNotFoundError(f"No .scip files found in {directory}")
    results: list[ScipImportResult] = []
    if repo_name:
        repo_path = _repo_path(config, repo_name)
        store.delete_scip_for_repo(repo_name)
        graph = load_graph(store)
        merged = ScipImportResult(repo=repo_name, path=str(directory))
        for index_path in indexes:
            index = parse_scip_file(index_path)
            partial = _apply_index(
                graph,
                index,
                repo_name=repo_name,
                repo_path=repo_path,
                index_path=index_path,
            )
            merged.documents += partial.documents
            merged.symbols = partial.symbols
            merged.definitions += partial.definitions
            merged.references += partial.references
            merged.implementations += partial.implementations
            merged.skipped_local += partial.skipped_local
            merged.tool_name = partial.tool_name or merged.tool_name
        store.replace_graph(graph, meta=store.meta())
        store.update_counts()
        results.append(merged)
        return results
    known = {repo.name: repo for repo in (config.repos if config else [])}
    for index_path in indexes:
        name = index_path.stem
        repo = known.get(name)
        results.append(
            import_scip_repo(
                store,
                repo_name=name,
                index_path=index_path,
                repo_path=repo.path if repo else None,
            )
        )
    return results


def _apply_index(
    graph: Graph,
    index: ScipIndex,
    *,
    repo_name: str,
    repo_path: Path | None,
    index_path: Path,
) -> ScipImportResult:
    result = ScipImportResult(
        repo=repo_name,
        path=str(index_path),
        documents=len(index.documents),
        tool_name=index.metadata.tool_name,
    )
    repo_node = _ensure_repo_node(graph, repo_name, repo_path)
    info_by_symbol = _index_symbol_information(index)
    seen_symbols: set[str] = set()

    for document in index.documents:
        relative = document.relative_path.replace("\\", "/")
        file_node = _ensure_file_node(graph, repo_node, repo_name, relative, document.language)
        for occurrence in document.occurrences:
            if not occurrence.symbol:
                continue
            parsed = parse_symbol(occurrence.symbol, repo=repo_name, path=relative)
            if parsed.local:
                result.skipped_local += 1
                continue
            info = info_by_symbol.get(occurrence.symbol)
            symbol_node = _ensure_scip_symbol(
                graph,
                parsed,
                info=info,
                language=document.language,
                repo_name=repo_name,
            )
            seen_symbols.add(symbol_node.id)
            extra = _occurrence_extra(occurrence, parsed, repo_name, relative, index)
            source_id = file_node.id if file_node is not None else repo_node.id
            if occurrence.is_definition:
                graph.add_edge(
                    Edge(
                        src=source_id,
                        dst=symbol_node.id,
                        kind=EdgeKind.SCIP_DEFINES,
                        extra=extra,
                    )
                )
                result.definitions += 1
                _link_treesitter_symbol(graph, repo_name, relative, symbol_node, occurrence)
            else:
                graph.add_edge(
                    Edge(
                        src=source_id,
                        dst=symbol_node.id,
                        kind=EdgeKind.SCIP_REFERENCES,
                        extra=extra,
                    )
                )
                result.references += 1
        for info in document.symbols:
            parsed = parse_symbol(info.symbol, repo=repo_name, path=relative)
            if parsed.local or not parsed.canonical_symbol:
                continue
            symbol_node = _ensure_scip_symbol(
                graph,
                parsed,
                info=info,
                language=document.language,
                repo_name=repo_name,
            )
            seen_symbols.add(symbol_node.id)
            result.implementations += _add_relationships(
                graph,
                symbol_node,
                info,
                repo_name=repo_name,
                language=document.language,
            )

    for info in index.external_symbols:
        parsed = parse_symbol(info.symbol)
        if parsed.local or not parsed.canonical_symbol:
            continue
        symbol_node = _ensure_scip_symbol(
            graph,
            parsed,
            info=info,
            language="",
            repo_name=repo_name,
        )
        seen_symbols.add(symbol_node.id)
        result.implementations += _add_relationships(
            graph,
            symbol_node,
            info,
            repo_name=repo_name,
            language="",
        )

    result.symbols = len(seen_symbols)
    return result


def _index_symbol_information(index: ScipIndex) -> dict[str, ScipSymbolInformation]:
    mapping: dict[str, ScipSymbolInformation] = {}
    for document in index.documents:
        for info in document.symbols:
            mapping[info.symbol] = info
    for info in index.external_symbols:
        mapping.setdefault(info.symbol, info)
    return mapping


def _ensure_repo_node(graph: Graph, repo_name: str, repo_path: Path | None) -> Node:
    node_id = repo_id(repo_name)
    existing = graph.nodes.get(node_id)
    if existing is not None:
        return existing
    node = Node(
        id=node_id,
        kind=NodeKind.REPOSITORY,
        name=repo_name,
        qualified_name=repo_name,
        repo=repo_name,
        path=str(repo_path) if repo_path else None,
        extra={"source": "scip"},
    )
    return graph.add_node(node)


def _ensure_file_node(
    graph: Graph,
    repo_node: Node,
    repo_name: str,
    relative: str,
    language: str,
) -> Node:
    node_id = file_id(repo_name, relative)
    existing = graph.nodes.get(node_id)
    if existing is None:
        existing = graph.add_node(
            Node(
                id=node_id,
                kind=NodeKind.FILE,
                name=Path(relative).name,
                qualified_name=f"{repo_name}:{relative}",
                repo=repo_name,
                path=relative,
                language=language or None,
                extra={"source": "scip"},
            )
        )
    graph.add_edge(Edge(src=repo_node.id, dst=existing.id, kind=EdgeKind.CONTAINS))
    return existing


def _ensure_scip_symbol(
    graph: Graph,
    parsed: ParsedSymbol,
    *,
    info: ScipSymbolInformation | None,
    language: str,
    repo_name: str,
) -> Node:
    node_id = scip_symbol_id(parsed.canonical_symbol)
    display = display_name_for(parsed, fallback=(info.display_name if info else ""))
    documentation = "\n".join(info.documentation) if info and info.documentation else ""
    kind = kind_name(info.kind) if info else None
    extra: dict[str, Any] = {
        "symbol": parsed.raw,
        "canonical_symbol": parsed.canonical_symbol,
        "package": parsed.package,
        "version": parsed.version,
        "manager": parsed.manager,
        "scheme": parsed.scheme,
        "descriptor": parsed.descriptor,
        "kind": kind,
        "documentation": documentation,
        "source": "scip",
        "repos": [repo_name],
    }
    existing = graph.nodes.get(node_id)
    if existing is not None:
        repos = list(existing.extra.get("repos") or [])
        if repo_name not in repos:
            repos.append(repo_name)
        extra["repos"] = repos
        if existing.extra.get("documentation") and not documentation:
            extra["documentation"] = existing.extra.get("documentation")
        if existing.extra.get("kind") and not kind:
            extra["kind"] = existing.extra.get("kind")
        if existing.extra.get("version") and parsed.version:
            extra["versions"] = sorted(
                {
                    str(existing.extra.get("version")),
                    parsed.version,
                    *[str(item) for item in (existing.extra.get("versions") or [])],
                }
            )
    node = Node(
        id=node_id,
        kind=NodeKind.SCIP_SYMBOL,
        name=display,
        qualified_name=parsed.canonical_symbol,
        language=language or None,
        symbol_kind=kind,
        extra=extra,
    )
    return graph.add_node(node)


def _add_relationships(
    graph: Graph,
    symbol_node: Node,
    info: ScipSymbolInformation,
    *,
    repo_name: str,
    language: str,
) -> int:
    added = 0
    for relationship in info.relationships:
        if not relationship.symbol:
            continue
        parsed = parse_symbol(relationship.symbol)
        if parsed.local or not parsed.canonical_symbol:
            continue
        target = _ensure_scip_symbol(
            graph,
            parsed,
            info=None,
            language=language,
            repo_name=repo_name,
        )
        extra = {
            "source": "scip",
            "repo": repo_name,
            "is_reference": relationship.is_reference,
            "is_implementation": relationship.is_implementation,
            "is_type_definition": relationship.is_type_definition,
            "is_definition": relationship.is_definition,
        }
        if relationship.is_implementation:
            graph.add_edge(
                Edge(
                    src=symbol_node.id,
                    dst=target.id,
                    kind=EdgeKind.SCIP_IMPLEMENTS,
                    extra=extra,
                )
            )
            added += 1
        elif relationship.is_reference or relationship.is_type_definition or relationship.is_definition:
            graph.add_edge(
                Edge(
                    src=symbol_node.id,
                    dst=target.id,
                    kind=EdgeKind.SCIP_REFERENCES,
                    extra=extra,
                )
            )
    return added


def _link_treesitter_symbol(
    graph: Graph,
    repo_name: str,
    relative: str,
    scip_node: Node,
    occurrence: ScipOccurrence,
) -> None:
    start_line = None
    if occurrence.range is not None:
        start_line = occurrence.range.start_line + 1
    for node in graph.nodes.values():
        if node.kind != NodeKind.SYMBOL or node.repo != repo_name or node.path != relative:
            continue
        if node.name != scip_node.name:
            continue
        if (
            start_line is not None
            and node.start_line is not None
            and node.start_line != start_line
            and abs(node.start_line - start_line) > 2
        ):
            # Allow a definition range that sits on the declaration line.
            continue
        graph.add_edge(
            Edge(
                src=node.id,
                dst=scip_node.id,
                kind=EdgeKind.DEFINES,
                extra={"source": "scip", "linked": True, "repo": repo_name},
            )
        )


def _occurrence_extra(
    occurrence: ScipOccurrence,
    parsed: ParsedSymbol,
    repo_name: str,
    relative: str,
    index: ScipIndex,
) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "source": "scip",
        "repo": repo_name,
        "path": relative,
        "symbol": parsed.raw,
        "canonical_symbol": parsed.canonical_symbol,
        "roles": occurrence.role_names(),
        "symbol_roles": occurrence.symbol_roles,
        "tool": index.metadata.tool_name,
    }
    if occurrence.range is not None:
        extra.update(
            {
                "start_line": occurrence.range.start_line + 1,
                "start_character": occurrence.range.start_character,
                "end_line": occurrence.range.end_line + 1,
                "end_character": occurrence.range.end_character,
                "scip_range": (
                    f"{occurrence.range.start_line}:{occurrence.range.start_character}:"
                    f"{occurrence.range.end_line}:{occurrence.range.end_character}"
                ),
            }
        )
    if occurrence.symbol_roles & 0x2:
        extra["role"] = "import"
    elif occurrence.symbol_roles & 0x4:
        extra["role"] = "write"
    elif occurrence.symbol_roles & 0x8:
        extra["role"] = "read"
    elif occurrence.is_definition:
        extra["role"] = "definition"
    else:
        extra["role"] = "reference"
    return extra


def _repo_path(config: CrossGraphConfig | None, repo_name: str) -> Path | None:
    if config is None:
        return None
    for repo in config.repos:
        if repo.name == repo_name:
            return repo.path
    return None

