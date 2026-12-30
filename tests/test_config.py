from __future__ import annotations

from pathlib import Path

import pytest

from crossgraph.config import ConfigError, discover_repos, load_config, parse_config, sqlite_url


def test_load_fixture_config(multi_repo_root: Path) -> None:
    config = load_config(config_path=multi_repo_root / "crossgraph.yaml")
    names = [repo.name for repo in config.repos]
    assert names == ["frontend", "order-service", "inventory-service", "fulfillment"]


def test_discover_child_directories(multi_repo_root: Path) -> None:
    repos = discover_repos(multi_repo_root)
    names = {repo.name for repo in repos}
    assert "frontend" in names
    assert "order-service" in names


def test_sqlite_readonly_url(tmp_path: Path) -> None:
    db_path = tmp_path / "graph.db"
    url = sqlite_url(f"sqlite:///{db_path}", readonly=True)
    assert "immutable=1" in url
    assert "mode=ro" in url


def test_missing_explicit_config_raises_config_error(tmp_path: Path) -> None:
    missing = tmp_path / "nope.yaml"
    with pytest.raises(ConfigError, match="Configuration file not found"):
        load_config(config_path=missing, workspace=tmp_path)


def test_config_directory_raises_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="directory, not a file"):
        load_config(config_path=tmp_path, workspace=tmp_path)


def test_invalid_yaml_raises_config_error(tmp_path: Path) -> None:
    path = tmp_path / "crossgraph.yaml"
    path.write_text("repos: [\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_config(config_path=path, workspace=tmp_path)


def test_non_mapping_root_raises_config_error(tmp_path: Path) -> None:
    path = tmp_path / "crossgraph.yaml"
    path.write_text("- just-a-list\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="YAML mapping"):
        load_config(config_path=path, workspace=tmp_path)


def test_repos_must_be_a_list(tmp_path: Path) -> None:
    path = tmp_path / "crossgraph.yaml"
    path.write_text("repos: frontend\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="`repos` must be a list"):
        load_config(config_path=path, workspace=tmp_path)


def test_repo_item_must_be_path_or_mapping(tmp_path: Path) -> None:
    path = tmp_path / "crossgraph.yaml"
    path.write_text("repos:\n  - 12\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"repos\[0\]"):
        load_config(config_path=path, workspace=tmp_path)


def test_database_must_be_a_mapping(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="`database` must be a mapping"):
        parse_config({"database": "sqlite:///./graph.db"}, workspace=tmp_path)


def test_ignore_must_be_a_list_of_strings(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="`ignore` must be a list"):
        parse_config({"ignore": "generated"}, workspace=tmp_path)


def test_auth_tokens_from_config(tmp_path: Path) -> None:
    disabled = parse_config({"ui": {"enabled": False}}, workspace=tmp_path)
    assert disabled.ui_enabled is False

    config = parse_config(
        {"auth": {"api_token": "alpha", "api_tokens": ["beta"]}},
        workspace=tmp_path,
    )
    assert config.api_tokens == ["alpha", "beta"]


def test_auth_must_be_a_mapping(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="`auth` must be a mapping"):
        parse_config({"auth": "secret"}, workspace=tmp_path)


def test_empty_config_file_discovers_repos(tmp_path: Path) -> None:
    repo = tmp_path / "orders"
    repo.mkdir()
    (repo / ".git").mkdir()
    path = tmp_path / "crossgraph.yaml"
    path.write_text("", encoding="utf-8")
    config = load_config(config_path=path, workspace=tmp_path)
    assert [item.name for item in config.repos] == ["orders"]
