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


class ConfigError(ValueError):
    """Raised when crossgraph.yaml is missing, unreadable, or invalid."""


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
    api_tokens: list[str] = field(default_factory=list)
    ui_enabled: bool = True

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
    path = Path(config_path) if config_path is not None else find_config(workspace)
    if path is None:
        return CrossGraphConfig(
            name=workspace.name,
            workspace=workspace,
            repos=discover_repos(workspace),
        )
    path = path.expanduser()
    data = _read_config_mapping(path)
    return parse_config(data, workspace=path.parent.resolve(), source=path)


def parse_config(
    data: dict[str, Any],
    workspace: Path,
    *,
    source: Path | None = None,
) -> CrossGraphConfig:
    location = _config_location(source)
    if not isinstance(data, dict):
        raise ConfigError(
            f"{location} must be a YAML mapping (key: value), not {_type_name(data)}. "
            "See docs/configuration.md for the crossgraph.yaml schema."
        )
    repos = _parse_repos(data.get("repos"), workspace=workspace, location=location)
    if not repos:
        repos = discover_repos(workspace)
    db_url = _parse_db_url(data, location=location)
    ignore = _parse_ignore(data.get("ignore"), location=location)
    api_tokens = _parse_api_tokens(data.get("auth"), location=location)
    ui_enabled = _parse_ui_enabled(data.get("ui"), location=location)
    name = data.get("name")
    if name is not None and not isinstance(name, str):
        raise ConfigError(
            f"{location}: `name` must be a string, not {_type_name(name)}."
        )
    return CrossGraphConfig(
        name=str(name or workspace.name),
        workspace=workspace,
        repos=repos,
        db_url=db_url,
        ignore=ignore,
        api_tokens=api_tokens,
        ui_enabled=ui_enabled,
    )


def _config_location(source: Path | None) -> str:
    if source is None:
        return "crossgraph.yaml"
    return str(source)


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    return type(value).__name__


def _read_config_mapping(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(
            f"Configuration file not found: {path}. "
            "Pass --config with an existing crossgraph.yaml or crossgraph.yml, "
            "or run `crossgraph init` to create one."
        )
    if path.is_dir():
        raise ConfigError(
            f"Configuration path is a directory, not a file: {path}. "
            "Pass --config with the path to crossgraph.yaml."
        )
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ConfigError(
            f"Configuration file {path} is not valid UTF-8 ({exc}). "
            "Save crossgraph.yaml as UTF-8 and try again."
        ) from exc
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise ConfigError(
            f"Could not read configuration file {path}: {detail}. "
            "Check that the file exists and is readable."
        ) from exc
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(
            f"Invalid YAML in {path}: {_yaml_error_detail(exc)}. "
            "Fix the YAML syntax, then rerun the command."
        ) from exc
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigError(
            f"Configuration file {path} must be a YAML mapping (key: value), "
            f"not {_type_name(loaded)}. "
            "See docs/configuration.md for the crossgraph.yaml schema."
        )
    return loaded


def _yaml_error_detail(exc: yaml.YAMLError) -> str:
    problem = getattr(exc, "problem", None)
    mark = getattr(exc, "problem_mark", None)
    if problem and mark is not None:
        return f"{problem} at line {mark.line + 1}, column {mark.column + 1}"
    if problem:
        return str(problem)
    first_line = str(exc).strip().splitlines()
    return first_line[0] if first_line else "could not parse YAML"


def _parse_repos(raw: Any, *, workspace: Path, location: str) -> list[RepoConfig]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError(
            f"{location}: `repos` must be a list of repository paths or mappings, "
            f"not {_type_name(raw)}."
        )
    repos: list[RepoConfig] = []
    for index, item in enumerate(raw):
        repos.append(_parse_repo_item(item, index=index, workspace=workspace, location=location))
    return repos


def _parse_repo_item(
    item: Any,
    *,
    index: int,
    workspace: Path,
    location: str,
) -> RepoConfig:
    prefix = f"{location}: repos[{index}]"
    if isinstance(item, str):
        if not item.strip():
            raise ConfigError(f"{prefix} must be a non-empty repository path.")
        repo_path = (workspace / item).resolve()
        return RepoConfig(name=repo_path.name, path=repo_path)
    if not isinstance(item, dict):
        raise ConfigError(
            f"{prefix} must be a string path or a mapping with `name` and `path`, "
            f"not {_type_name(item)}."
        )
    raw_path = item.get("path")
    raw_name = item.get("name")
    if raw_path is not None and not isinstance(raw_path, (str, Path)):
        raise ConfigError(f"{prefix}.path must be a string, not {_type_name(raw_path)}.")
    if raw_name is not None and not isinstance(raw_name, str):
        raise ConfigError(f"{prefix}.name must be a string, not {_type_name(raw_name)}.")
    if raw_path is None and raw_name is None:
        raise ConfigError(f"{prefix} must include `name` or `path`.")
    name = str(raw_name or Path(str(raw_path)).name)
    if not name.strip():
        raise ConfigError(f"{prefix}.name must be a non-empty string.")
    repo_path = (workspace / str(raw_path if raw_path is not None else name)).resolve()
    scip_index = _optional_path(workspace, item.get("scip_index"), location=f"{prefix}.scip_index")
    return RepoConfig(name=name, path=repo_path, scip_index=scip_index)


def _parse_db_url(data: dict[str, Any], *, location: str) -> str | None:
    database = data.get("database")
    if database is None:
        database = {}
    elif not isinstance(database, dict):
        raise ConfigError(
            f"{location}: `database` must be a mapping with an optional `url`, "
            f"not {_type_name(database)}."
        )
    db_url = data.get("db_url")
    nested = database.get("url")
    if db_url is not None and not isinstance(db_url, str):
        raise ConfigError(f"{location}: `db_url` must be a string, not {_type_name(db_url)}.")
    if nested is not None and not isinstance(nested, str):
        raise ConfigError(
            f"{location}: `database.url` must be a string, not {_type_name(nested)}."
        )
    chosen = db_url or nested
    return str(chosen) if chosen else None


def _parse_api_tokens(raw: Any, *, location: str) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, dict):
        raise ConfigError(
            f"{location}: `auth` must be a mapping with optional `api_token` or `api_tokens`, "
            f"not {_type_name(raw)}."
        )
    tokens: list[str] = []
    single = raw.get("api_token")
    if single is not None:
        if not isinstance(single, str) or not single.strip():
            raise ConfigError(f"{location}: `auth.api_token` must be a non-empty string.")
        tokens.append(single.strip())
    multiple = raw.get("api_tokens")
    if multiple is None:
        return tokens
    if isinstance(multiple, str):
        tokens.extend(part.strip() for part in multiple.split(",") if part.strip())
        return tokens
    if not isinstance(multiple, list):
        raise ConfigError(
            f"{location}: `auth.api_tokens` must be a list of strings, not {_type_name(multiple)}."
        )
    for index, item in enumerate(multiple):
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(
                f"{location}: auth.api_tokens[{index}] must be a non-empty string."
            )
        tokens.append(item.strip())
    return tokens


def _parse_ui_enabled(raw: Any, *, location: str) -> bool:
    if raw is None:
        return True
    if isinstance(raw, bool):
        return raw
    if not isinstance(raw, dict):
        raise ConfigError(
            f"{location}: `ui` must be a mapping with optional `enabled`, not {_type_name(raw)}."
        )
    enabled = raw.get("enabled")
    if enabled is None:
        return True
    if not isinstance(enabled, bool):
        raise ConfigError(f"{location}: `ui.enabled` must be a boolean, not {_type_name(enabled)}.")
    return enabled


def _parse_ignore(raw: Any, *, location: str) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError(
            f"{location}: `ignore` must be a list of directory names, not {_type_name(raw)}."
        )
    ignore: list[str] = []
    for index, item in enumerate(raw):
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(
                f"{location}: ignore[{index}] must be a non-empty string, not {_type_name(item)}."
            )
        ignore.append(item)
    return ignore


def _optional_path(workspace: Path, value: Any, *, location: str = "scip_index") -> Path | None:
    if not value:
        return None
    if not isinstance(value, (str, Path)):
        raise ConfigError(f"{location} must be a string path, not {_type_name(value)}.")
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
