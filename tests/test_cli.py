from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from crossgraph.cli import app

runner = CliRunner()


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
