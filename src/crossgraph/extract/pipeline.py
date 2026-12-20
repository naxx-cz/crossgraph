"""Per-file and per-repository extraction pipeline."""

from __future__ import annotations

from pathlib import Path

from crossgraph.config import IGNORE_DIR_NAMES, RepoConfig
from crossgraph.extract.backends import extract_backends
from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.bpmn import extract_bpmn, is_bpmn_file, is_dmn_file
from crossgraph.extract.http import extract_http
from crossgraph.extract.infra import extract_infra, is_infra_file
from crossgraph.extract.jpa import extract_orm_tables
from crossgraph.extract.jvm.messaging import extract_jvm_messaging
from crossgraph.extract.jvm.sql import extract_jvm_sql
from crossgraph.extract.languages import extract_language, language_for_path
from crossgraph.extract.messaging import extract_deep_messaging, extract_messaging
from crossgraph.extract.migrations import extract_migrations, is_migration_file
from crossgraph.extract.openapi import extract_openapi, is_openapi_config
from crossgraph.extract.rpc import extract_rpc
from crossgraph.extract.sql import extract_sql
from crossgraph.extract.web import extract_web
from crossgraph.ids import file_id, repo_id
from crossgraph.models import Edge, EdgeKind, Graph, Node, NodeKind

MAX_FILE_BYTES = 1_000_000
TEXT_SUFFIXES = {
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".java",
    ".go",
    ".cs",
    ".kt",
    ".kts",
    ".sql",
    ".yml",
    ".yaml",
    ".properties",
    ".json",
    ".proto",
    ".graphql",
    ".gql",
    ".graphqls",
    ".xml",
    ".prisma",
    ".bpmn",
    ".dmn",
}

MESSAGING_CONFIG_NAMES = {
    "application.yml",
    "application.yaml",
    "application.properties",
    "asyncapi.yaml",
    "asyncapi.yml",
    "asyncapi.json",
}


def extract_file(ctx: FileContext) -> Extraction:
    result = Extraction()
    result.extend(extract_language(ctx))
    result.extend(extract_http(ctx))
    result.extend(extract_sql(ctx))
    result.extend(extract_jvm_sql(ctx))
    result.extend(extract_messaging(ctx))
    result.extend(extract_deep_messaging(ctx))
    result.extend(extract_jvm_messaging(ctx))
    result.extend(extract_orm_tables(ctx))
    result.extend(extract_rpc(ctx))
    result.extend(extract_openapi(ctx))
    result.extend(extract_web(ctx))
    result.extend(extract_backends(ctx))
    result.extend(extract_migrations(ctx))
    result.extend(extract_infra(ctx))
    result.extend(extract_bpmn(ctx))
    return result


def extract_repository(repo: RepoConfig, graph: Graph, ignore: list[str] | None = None) -> None:
    repo_node = Node(
        id=repo_id(repo.name),
        kind=NodeKind.REPOSITORY,
        name=repo.name,
        qualified_name=repo.name,
        repo=repo.name,
        path=str(repo.path),
        extra={"root": str(repo.path)},
    )
    graph.add_node(repo_node)
    ignore_names = set(IGNORE_DIR_NAMES)
    ignore_names.update(ignore or [])
    if not repo.path.exists():
        return
    for path in _iter_files(repo.path, ignore_names):
        relative = path.relative_to(repo.path).as_posix()
        language = language_for_path(relative)
        suffix = path.suffix.lower()
        if (
            language is None
            and suffix != ".sql"
            and suffix not in {".proto", ".graphql", ".gql", ".graphqls", ".xml", ".prisma", ".bpmn", ".dmn"}
            and not _is_messaging_config(path)
            and not is_openapi_config(path.name)
            and not is_infra_file(path.name, relative)
            and not is_migration_file(path.name, relative)
            and not is_bpmn_file(path, relative_path=relative)
            and not is_dmn_file(path, relative_path=relative)
            and suffix not in {".yml", ".yaml", ".properties"}
        ):
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if len(data) > MAX_FILE_BYTES or b"\x00" in data:
            continue
        source = data.decode("utf-8", errors="replace")
        file_node = Node(
            id=file_id(repo.name, relative),
            kind=NodeKind.FILE,
            name=path.name,
            qualified_name=f"{repo.name}:{relative}",
            repo=repo.name,
            path=relative,
            language=language
            or (
                "sql"
                if suffix == ".sql"
                else "proto"
                if suffix == ".proto"
                else "graphql"
                if suffix in {".graphql", ".gql", ".graphqls"}
                else "prisma"
                if suffix == ".prisma"
                else "xml"
                if suffix == ".xml"
                else "bpmn"
                if suffix == ".bpmn"
                else "dmn"
                if suffix == ".dmn"
                else "yaml"
                if suffix in {".yml", ".yaml"}
                else None
            ),
        )
        graph.add_node(file_node)
        graph.add_edge(Edge(src=repo_node.id, dst=file_node.id, kind=EdgeKind.CONTAINS))
        ctx = FileContext(
            repo=repo.name,
            repo_root=repo.path,
            path=path,
            relative_path=relative,
            language=language,
            source=source,
            source_bytes=data,
        )
        extraction = extract_file(ctx)
        for node in extraction.nodes:
            graph.add_node(node)
        for edge in extraction.edges:
            graph.add_edge(edge)


def _iter_files(root: Path, ignore_names: set[str]) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in ignore_names for part in path.parts):
            continue
        suffix = path.suffix.lower()
        if suffix not in TEXT_SUFFIXES:
            continue
        if suffix == ".json" and not (_is_messaging_config(path) or is_openapi_config(path.name)):
            continue
        files.append(path)
    return files


def _is_messaging_config(path: Path) -> bool:
    name = path.name.lower()
    if name in MESSAGING_CONFIG_NAMES or name.startswith("asyncapi"):
        return True
    if name.startswith("application") and name.endswith((".yml", ".yaml", ".properties")):
        return True
    return name in {"microprofile-config.properties"}
