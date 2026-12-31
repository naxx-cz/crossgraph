"""Per-file and per-repository extraction pipeline."""

from __future__ import annotations

from pathlib import Path

from crossgraph.config import IGNORE_DIR_NAMES, RepoConfig
from crossgraph.extract.artifacts import extract_artifacts, is_artifact_manifest
from crossgraph.extract.backends import extract_backends
from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.bpmn import extract_bpmn, is_bpmn_file, is_dmn_file
from crossgraph.extract.contracts import extract_contracts, is_contract_file
from crossgraph.extract.datastores import extract_datastores
from crossgraph.extract.http import extract_http
from crossgraph.extract.infra import extract_infra, is_infra_file
from crossgraph.extract.jpa import extract_orm_tables
from crossgraph.extract.jvm.messaging import extract_jvm_messaging
from crossgraph.extract.jvm.scheduling import extract_spring_scheduling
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
    ".toml",
    ".gradle",
    ".csproj",
    ".props",
    ".mod",
    ".wsdl",
    ".xsd",
    ".avsc",
    ".avdl",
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
    result.extend(extract_spring_scheduling(ctx))
    result.extend(extract_rpc(ctx))
    result.extend(extract_openapi(ctx))
    result.extend(extract_web(ctx))
    result.extend(extract_backends(ctx))
    result.extend(extract_migrations(ctx))
    result.extend(extract_infra(ctx))
    result.extend(extract_bpmn(ctx))
    result.extend(extract_artifacts(ctx))
    result.extend(extract_contracts(ctx))
    result.extend(extract_datastores(ctx))
    return result


def ignore_names_for(ignore: list[str] | None = None) -> set[str]:
    names = set(IGNORE_DIR_NAMES)
    names.update(ignore or [])
    return names


def ensure_repo_node(repo: RepoConfig, graph: Graph) -> Node:
    repo_node = Node(
        id=repo_id(repo.name),
        kind=NodeKind.REPOSITORY,
        name=repo.name,
        qualified_name=repo.name,
        repo=repo.name,
        path=str(repo.path),
        extra={"root": str(repo.path)},
    )
    return graph.add_node(repo_node)


def is_indexable_file(path: Path, relative: str) -> bool:
    language = language_for_path(relative)
    suffix = path.suffix.lower()
    if language is not None:
        return True
    if suffix == ".sql":
        return True
    if suffix in {
        ".proto",
        ".graphql",
        ".gql",
        ".graphqls",
        ".xml",
        ".prisma",
        ".bpmn",
        ".dmn",
        ".wsdl",
        ".xsd",
        ".avsc",
        ".avdl",
    }:
        return True
    if is_contract_file(path, relative):
        return True
    if suffix == ".json" and _json_looks_like_schema(path):
        return True
    if _is_messaging_config(path) or is_openapi_config(path.name):
        return True
    if is_infra_file(path.name, relative) or is_migration_file(path.name, relative):
        return True
    if is_bpmn_file(path, relative_path=relative) or is_dmn_file(path, relative_path=relative):
        return True
    if is_artifact_manifest(path, relative):
        return True
    return suffix in {".yml", ".yaml", ".properties"}


def list_indexable_files(
    repo: RepoConfig, ignore: list[str] | None = None
) -> list[tuple[Path, str]]:
    if not repo.path.exists():
        return []
    files: list[tuple[Path, str]] = []
    for path in _iter_files(repo.path, ignore_names_for(ignore)):
        relative = path.relative_to(repo.path).as_posix()
        if is_indexable_file(path, relative):
            files.append((path, relative))
    return files


def extract_repository_file(repo: RepoConfig, graph: Graph, path: Path, relative: str) -> bool:
    """Extract one repository file into graph. Returns False when the file is skipped."""
    language = language_for_path(relative)
    suffix = path.suffix.lower()
    if not is_indexable_file(path, relative):
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if len(data) > MAX_FILE_BYTES or b"\x00" in data:
        return False
    source = data.decode("utf-8", errors="replace")
    repo_node = ensure_repo_node(repo, graph)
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
            else "toml"
            if suffix == ".toml"
            else "gradle"
            if suffix == ".gradle" or path.name.endswith(".gradle.kts")
            else "nuget"
            if suffix == ".csproj" or path.name.lower() == "directory.packages.props"
            else "wsdl"
            if suffix == ".wsdl"
            else "xsd"
            if suffix == ".xsd"
            else "avro"
            if suffix in {".avsc", ".avdl"}
            else "jsonschema"
            if path.name.lower().endswith(".schema.json")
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
    return True


def extract_repository(
    repo: RepoConfig,
    graph: Graph,
    ignore: list[str] | None = None,
    files: list[str] | None = None,
) -> None:
    ensure_repo_node(repo, graph)
    if not repo.path.exists():
        return
    selected = set(files) if files is not None else None
    for path, relative in list_indexable_files(repo, ignore):
        if selected is not None and relative not in selected:
            continue
        extract_repository_file(repo, graph, path, relative)


def _iter_files(root: Path, ignore_names: set[str]) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in ignore_names for part in path.parts):
            continue
        suffix = path.suffix.lower()
        relative = path.relative_to(root).as_posix()
        if suffix not in TEXT_SUFFIXES and not is_artifact_manifest(path, relative):
            continue
        if suffix == ".json" and not (
            _is_messaging_config(path)
            or is_openapi_config(path.name)
            or is_artifact_manifest(path, relative)
            or is_contract_file(path, relative)
            or _json_looks_like_schema(path)
        ):
            continue
        if suffix in {".toml", ".gradle", ".csproj", ".props", ".mod"} and not is_artifact_manifest(
            path, relative
        ):
            continue
        files.append(path)
    return files


def _json_looks_like_schema(path: Path) -> bool:
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        return False
    return '"$schema"' in head or "'$schema'" in head


def _is_messaging_config(path: Path) -> bool:
    name = path.name.lower()
    if name in MESSAGING_CONFIG_NAMES or name.startswith("asyncapi"):
        return True
    if name.startswith("application") and name.endswith((".yml", ".yaml", ".properties")):
        return True
    return name in {"microprofile-config.properties"}
