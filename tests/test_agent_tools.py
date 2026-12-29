from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
from typer.testing import CliRunner

from crossgraph.cli import app
from crossgraph.config import load_config
from crossgraph.mcp_server import configure_store, mcp
from crossgraph.query import QueryService
from crossgraph.query.diff import parse_unified_diff
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "agent-tools-multi-repo"

ORDER_EVENTS_DIFF = """\
diff --git a/src/main/java/com/example/orders/OrderEvents.java b/src/main/java/com/example/orders/OrderEvents.java
--- a/src/main/java/com/example/orders/OrderEvents.java
+++ b/src/main/java/com/example/orders/OrderEvents.java
@@ -13,5 +13,6 @@ public class OrderEvents {
     public void publishCreated(String sku) {
         kafkaTemplate.send("order-events", sku);
+        // retry publish for at-least-once delivery
         kafkaTemplate.send("dead-letter-events", sku);
     }
 }
diff --git a/src/main/java/com/example/orders/OrderController.java b/src/main/java/com/example/orders/OrderController.java
--- a/src/main/java/com/example/orders/OrderController.java
+++ b/src/main/java/com/example/orders/OrderController.java
@@ -20,6 +20,7 @@ public class OrderController {
     @PostMapping
     public String create(@RequestBody String sku) {
+        // validate sku before workflow start
         workflow.start(sku);
         events.publishCreated(sku);
         cache.remember(sku);
diff --git a/src/main/resources/db/migration/V1__orders.sql b/src/main/resources/db/migration/V1__orders.sql
--- a/src/main/resources/db/migration/V1__orders.sql
+++ b/src/main/resources/db/migration/V1__orders.sql
@@ -1,4 +1,5 @@
 CREATE TABLE orders (
     id BIGINT PRIMARY KEY,
     sku VARCHAR(64) NOT NULL,
+    status VARCHAR(32) NOT NULL DEFAULT 'NEW',
     qty INT NOT NULL
"""


@pytest.fixture()
def agent_store(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    yield store
    store.close()


def test_parse_unified_diff_headers_and_hunks() -> None:
    files = parse_unified_diff(ORDER_EVENTS_DIFF)
    paths = {item.path for item in files}
    assert "src/main/java/com/example/orders/OrderEvents.java" in paths
    assert "src/main/java/com/example/orders/OrderController.java" in paths
    assert "src/main/resources/db/migration/V1__orders.sql" in paths
    events = next(item for item in files if item.path.endswith("OrderEvents.java"))
    assert events.hunks
    assert events.hunks[0].new_start == 13
    assert events.hunks[0].overlaps(15, 15)


def test_impact_of_diff_unified_diff_kafka_sql_http(agent_store) -> None:
    queries = QueryService(agent_store)
    result = queries.impact_of_diff("order-service", diff=ORDER_EVENTS_DIFF, max_depth=3)
    assert "error" not in result
    topics = {item["name"] for item in result["touched_boundaries"].get("kafka_topic", [])}
    tables = {item["name"] for item in result["touched_boundaries"].get("db_table", [])}
    endpoints = {item["name"] for item in result["touched_boundaries"].get("http_endpoint", [])}
    assert "order-events" in topics
    assert "orders" in tables
    assert "POST /orders" in endpoints
    kafka_hit = next(item for item in result["touched_boundaries"]["kafka_topic"] if item["name"] == "order-events")
    assert kafka_hit["line_overlap"] is True

    impacted = {item["repo"]: item for item in result["impacted_repos"]}
    assert "fulfillment-worker" in impacted
    assert impacted["fulfillment-worker"]["risk"] == "high"
    assert "order-events" in impacted["fulfillment-worker"]["boundaries"] or "orders" in impacted[
        "fulfillment-worker"
    ]["boundaries"]
    assert "app/worker.py" in impacted["fulfillment-worker"]["files"]
    assert "gateway" in impacted
    assert impacted["gateway"]["risk"] == "medium"
    assert result["recommended_checks"]
    assert "fulfillment-worker" in result["summary"]
    assert "order-events" in result["summary"] or "kafka_topic" in result["summary"]


def test_impact_of_diff_changed_files_and_git_ref(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    _copy_fixture(workspace)
    repo_path = workspace / "order-service"
    _git_init(repo_path)
    events = repo_path / "src/main/java/com/example/orders/OrderEvents.java"
    events.write_text(events.read_text(encoding="utf-8") + "\n// touch\n", encoding="utf-8")
    _git_commit(repo_path, "touch kafka producer")

    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=workspace / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        queries = QueryService(store)
        by_files = queries.impact_of_diff(
            "order-service",
            changed_files=["src/main/java/com/example/orders/OrderEvents.java"],
        )
        assert "order-events" in {
            item["name"] for item in by_files["touched_boundaries"].get("kafka_topic", [])
        }
        by_ref = queries.impact_of_diff("order-service", git_ref="HEAD~1..HEAD")
        assert "error" not in by_ref
        assert by_ref["source"] == "git_ref"
        assert any(item["path"].endswith("OrderEvents.java") for item in by_ref["changed_files"])
        impacted = {item["repo"] for item in by_ref["impacted_repos"]}
        assert "fulfillment-worker" in impacted
    finally:
        store.close()


def test_find_orphan_boundaries_detects_dangling_contracts(agent_store) -> None:
    queries = QueryService(agent_store)
    result = queries.find_orphan_boundaries()
    unconsumed = {item["name"] for item in result["unconsumed_producers"]}
    unresolved = {item["name"] for item in result["unresolved_clients"]}
    unimplemented = {item["name"] for item in result["unimplemented_workflow_tasks"]}
    unused = {item["name"]: item["reason"] for item in result["unused_tables_or_datastores"]}
    assert "dead-letter-events" in unconsumed
    assert "GET /missing-endpoint" in unresolved
    assert "shipping-task" in unimplemented
    assert "order-archive" in unused
    assert "write-only" in unused["order-archive"]
    assert "order:{}" in unused
    assert "write-only" in unused["order:{}"]
    dead = next(item for item in result["unconsumed_producers"] if item["name"] == "dead-letter-events")
    assert dead["locations"]
    assert any(loc.get("file") for loc in dead["locations"])
    filtered = queries.find_orphan_boundaries(repo="gateway", kinds=["http_endpoint", "http"])
    assert filtered["unresolved_clients"]
    assert all(
        item["name"] == "GET /missing-endpoint" or item.get("repo") == "gateway"
        for item in filtered["unresolved_clients"]
    )


def test_explain_flow_polyglot_downstream_and_path(agent_store) -> None:
    queries = QueryService(agent_store)
    flow = queries.explain_flow("POST /orders", direction="downstream", max_depth=6)
    assert "error" not in flow
    edge_types = {hop["edge_type"] for hop in flow["hops"]}
    boundary_kinds = {hop["boundary_kind"] for hop in flow["hops"]}
    assert "KAFKA_PRODUCES" in edge_types or "KAFKA_CONSUMES" in edge_types
    assert "BPMN_STARTS_PROCESS" in edge_types or "bpmn_process" in boundary_kinds
    assert "S3_WRITES" in edge_types or "SQL_WRITES" in edge_types or "SQL_READS" in edge_types
    assert "order-service" in flow["repos_involved"]
    assert "fulfillment-worker" in flow["repos_involved"]
    assert flow["mermaid"].startswith("flowchart LR")
    assert "-->" in flow["mermaid"]
    assert "Step 1:" in flow["narrative"]

    path = queries.explain_flow(
        "createOrder",
        target="order-archive",
        direction="downstream",
        max_depth=8,
    )
    assert "error" not in path
    assert path["mode"] == "path"
    assert path["hops"]
    assert path["hops"][0]["edge_type"] == "HTTP_CALLS"
    assert any(hop["to_node"] == "order-archive" or hop["from_node"] == "order-archive" for hop in path["hops"])
    assert "HTTP_CALLS" in path["mermaid"]
    assert "flowchart LR" in path["mermaid"]
    assert "createOrder" in path["narrative"]


@pytest.mark.asyncio
async def test_mcp_agent_tools(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_store(db_url, readonly=True)
    async with Client(mcp) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert {"impact_of_diff", "find_orphan_boundaries", "explain_flow"} <= names
        impact = await client.call_tool(
            "impact_of_diff",
            {"repo": "order-service", "changed_files": ["src/main/java/com/example/orders/OrderEvents.java"]},
        )
        assert "fulfillment-worker" in {item["repo"] for item in impact.data["impacted_repos"]}
        assert impact.data["token_budget"] == 4000
        orphans = await client.call_tool("find_orphan_boundaries", {})
        assert orphans.data["counts"]["unconsumed_producers"] >= 1
        flow = await client.call_tool("explain_flow", {"start": "POST /orders"})
        assert flow.data["mermaid"].startswith("flowchart LR")
        assert flow.data["summary"]
        assert "narrative" not in flow.data
        tools = {tool.name: tool for tool in await client.list_tools()}
        assert "token_budget" in tools["impact_of_diff"].inputSchema["properties"]


def test_cli_agent_commands(tmp_path: Path) -> None:
    db_path = tmp_path / "graph.db"
    db_url = f"sqlite:///{db_path}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    runner = CliRunner()
    impact = runner.invoke(
        app,
        [
            "impact-diff",
            "--repo",
            "order-service",
            "--changed-file",
            "src/main/java/com/example/orders/OrderEvents.java",
            "--db-url",
            db_url,
            "--config",
            str(FIXTURE / "crossgraph.yaml"),
            "--workspace",
            str(FIXTURE),
        ],
    )
    assert impact.exit_code == 0, impact.output
    assert "fulfillment-worker" in impact.output
    orphans = runner.invoke(
        app,
        [
            "orphans",
            "--db-url",
            db_url,
            "--config",
            str(FIXTURE / "crossgraph.yaml"),
            "--workspace",
            str(FIXTURE),
        ],
    )
    assert orphans.exit_code == 0, orphans.output
    assert "dead-letter-events" in orphans.output
    flow = runner.invoke(
        app,
        [
            "explain-flow",
            "POST /orders",
            "--db-url",
            db_url,
            "--config",
            str(FIXTURE / "crossgraph.yaml"),
            "--workspace",
            str(FIXTURE),
        ],
    )
    assert flow.exit_code == 0, flow.output
    assert "flowchart LR" in flow.output


def _copy_fixture(destination: Path) -> None:
    import shutil

    shutil.copytree(FIXTURE, destination)


def _git_init(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "crossgraph@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "CrossGraph"], cwd=repo, check=True)
    _git_commit(repo, "initial")


def _git_commit(repo: Path, message: str) -> None:
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", message], cwd=repo, check=True, capture_output=True)
