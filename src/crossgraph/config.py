"""Workspace configuration loaded from crossgraph.yaml or discovered git repos."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_DB_PATH = Path(".crossgraph") / "graph.db"
CONFIG_FILENAMES = ("crossgraph.yaml", "crossgraph.yml")
IGNORE_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".idea",
        ".vscode",
        ".venv",
        "venv",
        "node_modules",
        "dist",
        "build",
        "target",
        "out",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "vendor",
        ".gradle",
        ".mvn",
        "coverage",
    }
)


@dataclass(slots=True)
class RepoConfig:
    name: str
    path: Path
    scip_index: Path | None = None


@dataclass
class CrossGraphConfig:
    name: str = "workspace"
    workspace: Path = field(default_factory=Path.cwd)
    repos: list[RepoConfig] = field(default_factory=list)
    db_url: str | None = None
    ignore: list[str] = field(default_factory=list)

    def resolved_db_url(self, override: str | None = None, *, readonly: bool = False) -> str:
        raw = override or env_database_url() or self.db_url
        if not raw:
            db_path = (self.workspace / DEFAULT_DB_PATH).resolve()
            raw = f"sqlite:///{db_path}"
        if raw.startswith("sqlite:///"):
            return sqlite_url(raw, readonly=readonly)
        return raw


def env_database_url() -> str | None:
    """Return the database URL from the environment, if set.

    ``CROSSGRAPH_DB_URL`` is the canonical variable. ``CROSSGRAPH_DATABASE_URL``
    is accepted as an alias for Docker Compose and Kubernetes manifests.
    """
    return os.environ.get("CROSSGRAPH_DB_URL") or os.environ.get("CROSSGRAPH_DATABASE_URL") or None


def sqlite_url(url: str, *, readonly: bool = False) -> str:
    path = url.removeprefix("sqlite:///")
    if path.startswith("file:"):
        return url if url.startswith("sqlite:///") else f"sqlite:///{path}"
    resolved = Path(path).expanduser()
    if not resolved.is_absolute():
        resolved = resolved.resolve()
    if readonly:
        return f"sqlite:///file:{resolved}?mode=ro&immutable=1&uri=true"
    return f"sqlite:///{resolved}"


def find_config(start: Path) -> Path | None:
    current = start.resolve()
    for candidate in (current, *current.parents):
        for name in CONFIG_FILENAMES:
            path = candidate / name
            if path.is_file():
                return path
    return None


def load_config(
    config_path: Path | None = None,
    workspace: Path | None = None,
) -> CrossGraphConfig:
    workspace = (workspace or Path.cwd()).resolve()
    path = config_path or find_config(workspace)
    if path is None:
        return CrossGraphConfig(
            name=workspace.name,
            workspace=workspace,
            repos=discover_repos(workspace),
        )
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return parse_config(data, workspace=path.parent.resolve())


def parse_config(data: dict[str, Any], workspace: Path) -> CrossGraphConfig:
    repos: list[RepoConfig] = []
    for item in data.get("repos") or []:
        if isinstance(item, str):
            repo_path = (workspace / item).resolve()
            repos.append(RepoConfig(name=repo_path.name, path=repo_path))
            continue
        name = str(item.get("name") or Path(str(item.get("path", "."))).name)
        repo_path = (workspace / str(item.get("path", name))).resolve()
        scip_index = _optional_path(workspace, item.get("scip_index"))
        repos.append(RepoConfig(name=name, path=repo_path, scip_index=scip_index))
    if not repos:
        repos = discover_repos(workspace)
    database = data.get("database") or {}
    db_url = data.get("db_url") or database.get("url")
    return CrossGraphConfig(
        name=str(data.get("name") or workspace.name),
        workspace=workspace,
        repos=repos,
        db_url=str(db_url) if db_url else None,
        ignore=list(data.get("ignore") or []),
    )


def _optional_path(workspace: Path, value: Any) -> Path | None:
    if not value:
        return None
    path = Path(str(value)).expanduser()
    if not path.is_absolute():
        path = workspace / path
    return path.resolve()


def discover_repos(workspace: Path) -> list[RepoConfig]:
    workspace = workspace.resolve()
    if (workspace / ".git").exists():
        return [RepoConfig(name=workspace.name, path=workspace)]
    repos: list[RepoConfig] = []
    if not workspace.is_dir():
        return repos
    for child in sorted(workspace.iterdir()):
        if child.is_dir() and (child / ".git").exists():
            repos.append(RepoConfig(name=child.name, path=child.resolve()))
    if repos:
        return repos
    # Fixture and non-git workspaces: treat immediate child directories as repos.
    for child in sorted(workspace.iterdir()):
        if child.is_dir() and child.name not in IGNORE_DIR_NAMES and not child.name.startswith("."):
            repos.append(RepoConfig(name=child.name, path=child.resolve()))
    return repos


def default_config_yaml(workspace_name: str = "workspace") -> str:
    return (
        f"name: {workspace_name}\n"
        "repos: []\n"
        "#  - name: frontend\n"
        "#    path: ./frontend\n"
        "database:\n"
        "  url: sqlite:///./.crossgraph/graph.db\n"
        "ignore: []\n"
    )
