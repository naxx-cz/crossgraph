from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from crossgraph import package_version
from crossgraph.cli import app

runner = CliRunner()


def test_version_flag_prints_package_metadata() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"crossgraph {package_version()}"
    short = runner.invoke(app, ["-V"])
    assert short.exit_code == 0, short.output
    assert short.stdout.strip() == f"crossgraph {package_version()}"


def test_missing_config_prints_actionable_error(tmp_path: Path) -> None:
    missing = tmp_path / "missing.yaml"
    result = runner.invoke(app, ["scan", "--config", str(missing), "--workspace", str(tmp_path)])
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.exit_code == 1
    assert "Traceback" not in combined
    assert "Configuration file not found" in combined
    assert str(missing) in combined
    assert "crossgraph init" in combined


def test_invalid_yaml_prints_actionable_error(tmp_path: Path) -> None:
    config = tmp_path / "crossgraph.yaml"
    config.write_text("repos: [\n  - name: broken\n", encoding="utf-8")
    result = runner.invoke(app, ["scan", "--config", str(config), "--workspace", str(tmp_path)])
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.exit_code == 1
    assert "Traceback" not in combined
    assert "Invalid YAML" in combined
    assert str(config) in combined


def test_non_mapping_config_prints_actionable_error(tmp_path: Path) -> None:
    config = tmp_path / "crossgraph.yaml"
    config.write_text("- frontend\n- order-service\n", encoding="utf-8")
    result = runner.invoke(app, ["search", "orders", "--config", str(config), "--workspace", str(tmp_path)])
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.exit_code == 1
    assert "Traceback" not in combined
    assert "YAML mapping" in combined


def test_init_scan_search_impact(tmp_path: Path, multi_repo_root: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    init_result = runner.invoke(app, ["init", "--workspace", str(workspace)])
    assert init_result.exit_code == 0
    assert (workspace / "crossgraph.yaml").exists()

    db_path = tmp_path / "graph.db"
    scan_result = runner.invoke(
        app,
        [
            "scan",
            "--config",
            str(multi_repo_root / "crossgraph.yaml"),
            "--workspace",
            str(multi_repo_root),
            "--db-url",
            f"sqlite:///{db_path}",
        ],
    )
    assert scan_result.exit_code == 0, scan_result.output
    summary = json.loads(scan_result.output)
    assert summary["nodes"] > 0
    assert "frontend" in summary["repos"]

    search_result = runner.invoke(
        app,
        ["search", "listOrders", "--db-url", f"sqlite:///{db_path}"],
    )
    assert search_result.exit_code == 0, search_result.output
    hits = json.loads(search_result.output)
    assert any(item["name"] == "listOrders" for item in hits)

    impact_result = runner.invoke(
        app,
        ["impact", "orders", "--db-url", f"sqlite:///{db_path}"],
    )
    assert impact_result.exit_code == 0, impact_result.output
    blast = json.loads(impact_result.output)
    assert "order-service" in blast["affected_repos"]
