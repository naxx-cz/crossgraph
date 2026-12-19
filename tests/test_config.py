from __future__ import annotations

from pathlib import Path

from crossgraph.config import discover_repos, load_config, sqlite_url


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
