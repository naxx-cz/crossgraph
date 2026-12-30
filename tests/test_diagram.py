from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp import Client
from typer.testing import CliRunner

from crossgraph.cli import app
from crossgraph.config import load_config
from crossgraph.diagram import (
    collect_blast_graph,
    collect_impact_graph,
    escape_mermaid_label,
    export_blast,
    export_impact,
    mermaid_id,
    node_group,
    render_html,
    render_mermaid,
    select_diagram,
)
from crossgraph.mcp_server import configure_store, mcp
from crossgraph.pr_comment import render_comment
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "multi-repo"

ORDER_EVENTS_DIFF = """\
diff --git a/src/main/java/com/example/orders/OrderEvents.java b/src/main/java/com/example/orders/OrderEvents.java
--- a/src/main/java/com/example/orders/OrderEvents.java
+++ b/src/main/java/com/example/orders/OrderEvents.java
@@ -12,6 +12,6 @@ public class OrderEvents {
     }
 
     public void publishCreated(Order order) {
-        kafkaTemplate.send("order-events", order.getSku());
+        kafkaTemplate.send("orders.created", order.getSku());
     }
 }
"""


def test_mermaid_id_and_label_escaping() -> None:
    node_id = mermaid_id('kafka_topic:order-events/"x"')
    assert node_id[0].isalpha() or node_id[0] == "_"
    assert ":" not in node_id
    assert '"' not in node_id
    assert mermaid_id("123abc").startswith("n_")
    escaped = escape_mermaid_label('say "hello" | orders #1')
    assert '"' not in escaped
    assert "|" not in escaped
    assert "#quot;" in escaped
    assert "#124;" in escaped
    assert "#35;" in escaped


def test_render_mermaid_groups_by_repo_and_labels_edges() -> None:
    graph = {
        "title": "demo",
        "origin_repo": "order-service",
        "nodes": [
            {
                "id": "file:order-service:OrderEvents.java",
                "kind": "file",
                "name": "OrderEvents.java",
                "repo": "order-service",
            },
            {"id": "kafka_topic:order-events", "kind": "kafka_topic", "name": "order-events"},
            {
                "id": "file:fulfillment:main.go",
                "kind": "file",
                "name": "main.go",
                "repo": "fulfillment",
            },
            {
                "id": "db_table:orders",
                "kind": "db_table",
                "name": 'orders "live"',
                "repo": None,
            },
            {
                "id": "k8s_service:order-service",
                "kind": "k8s_service",
                "name": "order-service",
                "repo": "order-service",
            },
        ],
        "edges": [
            {
                "src": "file:order-service:OrderEvents.java",
                "dst": "kafka_topic:order-events",
                "kind": "KAFKA_PRODUCES",
            },
            {
                "src": "file:fulfillment:main.go",
                "dst": "kafka_topic:order-events",
                "kind": "KAFKA_CONSUMES",
            },
            {
                "src": "file:order-service:OrderEvents.java",
                "dst": "db_table:orders",
                "kind": "SQL_WRITES",
            },
            {
                "src": "k8s_service:order-service",
                "dst": "file:order-service:OrderEvents.java",
                "kind": "DEPENDS_ON",
            },
        ],
        "seeds": ["file:order-service:OrderEvents.java"],
    }
    mermaid = render_mermaid(select_diagram(graph, max_items=25, token_budget=4000))
    assert mermaid.startswith("flowchart LR")
    assert 'subgraph ' in mermaid
    assert '["order-service"]' in mermaid
    assert '["fulfillment"]' in mermaid
    assert '["shared"]' in mermaid
    assert "|Kafka topic|" in mermaid
    assert "|SQL table|" in mermaid
    assert "|K8s|" in mermaid
    assert "orders #quot;live#quot;" in mermaid
    assert mermaid.index('["order-service"]') < mermaid.index('["fulfillment"]')


def test_select_diagram_truncates_and_marks() -> None:
    nodes = [
        {
            "id": f"file:repo-{index}:File{index}.java",
            "kind": "file",
            "name": f"File{index}.java",
            "repo": f"repo-{index}",
        }
        for index in range(8)
    ]
    edges = [
        {"src": nodes[index]["id"], "dst": nodes[index + 1]["id"], "kind": "HTTP_CALLS"}
        for index in range(7)
    ]
    selected = select_diagram(
        {"nodes": nodes, "edges": edges, "seeds": [nodes[0]["id"]], "origin_repo": "repo-0"},
        max_items=3,
        token_budget=4000,
    )
    assert selected["truncated"] is True
    assert selected["omitted"]["nodes"] == 5
    assert len(selected["nodes"]) == 3
    mermaid = render_mermaid(selected)
    assert "truncated" in mermaid
    assert "truncated_note" in mermaid
    html = render_html(selected, mermaid=mermaid)
    assert "Diagram truncated" in html
    assert "jsdelivr" in html
    assert "<table>" in html


def test_html_includes_confidence_and_evidence() -> None:
    graph = select_diagram(
        {
            "title": "Impact diff: order-service",
            "summary": "Kafka rename",
            "nodes": [
                {"id": "a", "kind": "file", "name": "OrderEvents.java", "repo": "order-service"},
                {"id": "b", "kind": "kafka_topic", "name": "order-events"},
            ],
            "edges": [
                {
                    "src": "a",
                    "dst": "b",
                    "kind": "KAFKA_PRODUCES",
                    "confidence": 0.92,
                    "rule": "kafka_topic_name",
                    "evidence": [
                        {"repo": "order-service", "path": "OrderEvents.java", "line": 15},
                    ],
                }
            ],
            "seeds": ["a"],
            "impacted_repos": [{"repo": "order-service", "risk": "high", "distance": 0}],
        },
        max_items=25,
        token_budget=4000,
        include_evidence=True,
    )
    html = render_html(graph)
    assert "0.92" in html
    assert "kafka_topic_name" in html
    assert "OrderEvents.java:15" in html
    assert "Affected items" in html
    assert node_group({"kind": "kafka_topic", "name": "order-events"}) == "shared"


def test_fixture_impact_and_blast_exports(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        queries = QueryService(store)
        impact = queries.impact_of_diff("order-service", diff=ORDER_EVENTS_DIFF)
        exported = export_impact(store, impact, fmt="html", max_items=25, token_budget=8000)
        mermaid = exported["mermaid"]
        assert mermaid.startswith("flowchart LR")
        assert "subgraph " in mermaid
        assert "order-service" in mermaid
        assert "Kafka topic" in mermaid or "order-events" in mermaid
        assert "fulfillment" in mermaid or "inventory-service" in mermaid
        html = exported["html"]
        assert html.startswith("<!DOCTYPE html>")
        assert "order-events" in html
        collected = collect_impact_graph(store, impact)
        assert collected["nodes"]
        blast = queries.blast_radius("order-events")
        blast_export = export_blast(blast, fmt="mermaid", max_items=25, token_budget=8000)
        assert blast_export["mermaid"].startswith("flowchart LR")
        assert collect_blast_graph(blast)["seeds"]
    finally:
        store.close()


def test_cli_impact_diff_mermaid_and_html(tmp_path: Path) -> None:
    db_path = tmp_path / "graph.db"
    db_url = f"sqlite:///{db_path}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    runner = CliRunner()
    mermaid_path = tmp_path / "impact.mmd"
    mermaid = runner.invoke(
        app,
        [
            "impact-diff",
            "--repo",
            "order-service",
            "--diff",
            ORDER_EVENTS_DIFF,
            "--format",
            "mermaid",
            "--output",
            str(mermaid_path),
            "--db-url",
            db_url,
            "--config",
            str(FIXTURE / "crossgraph.yaml"),
            "--workspace",
            str(FIXTURE),
        ],
    )
    assert mermaid.exit_code == 0, mermaid.output
    text = mermaid_path.read_text(encoding="utf-8")
    assert text.startswith("flowchart LR")
    assert "subgraph " in text

    html_path = tmp_path / "impact.html"
    html_result = runner.invoke(
        app,
        [
            "impact",
            "order-events",
            "--format",
            "html",
            "--output",
            str(html_path),
            "--db-url",
            db_url,
        ],
    )
    assert html_result.exit_code == 0, html_result.output
    html = html_path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html
    assert "flowchart LR" in html
    assert "Affected items" in html

    bad = runner.invoke(
        app,
        [
            "impact-diff",
            "--repo",
            "order-service",
            "--changed-file",
            "src/main/java/com/example/orders/OrderEvents.java",
            "--format",
            "svg",
            "--db-url",
            db_url,
        ],
    )
    assert bad.exit_code != 0


@pytest.mark.asyncio
async def test_mcp_export_diagram_and_format(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_store(db_url, readonly=True)
    async with Client(mcp) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert "export_diagram" in names
        impact = await client.call_tool(
            "impact_of_diff",
            {
                "repo": "order-service",
                "diff": ORDER_EVENTS_DIFF,
                "format": "mermaid",
                "token_budget": 8000,
            },
        )
        assert impact.data["format"] == "mermaid"
        assert impact.data["mermaid"].startswith("flowchart LR")
        assert "subgraph " in impact.data["mermaid"]
        blast = await client.call_tool(
            "blast_radius",
            {"name_or_id": "order-events", "format": "mermaid", "token_budget": 8000},
        )
        assert blast.data["mermaid"].startswith("flowchart LR")
        exported = await client.call_tool(
            "export_diagram",
            {"name_or_id": "orders", "format": "html", "token_budget": 8000},
        )
        assert exported.data["format"] == "html"
        assert exported.data["html"].startswith("<!DOCTYPE html>")
        json_blast = await client.call_tool("blast_radius", {"name_or_id": "orders"})
        assert "affected_repos" in json_blast.data
        assert "nodes" in json_blast.data


def test_comment_diagram_is_optional() -> None:
    markdown = render_comment(
        {
            "repo": "order-service",
            "summary": "Change in order-service.",
            "changed_files": [{"path": "OrderEvents.java"}],
            "touched_boundaries": {},
            "impacted_repos": [],
        }
    )
    assert "```mermaid" not in markdown
