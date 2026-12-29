from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastmcp import Client

from crossgraph.config import load_config
from crossgraph.mcp_server import configure_store, mcp
from crossgraph.query import QueryService
from crossgraph.query.compact import (
    DEFAULT_TOKEN_BUDGET,
    estimate_tokens,
    format_blast_radius,
    format_flow,
    format_impact,
    format_orphans,
    format_trace,
)
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "agent-tools-multi-repo"
MULTI_REPO = Path(__file__).parent / "fixtures" / "multi-repo"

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
"""


@pytest.fixture()
def agent_queries(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'agent-graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    yield QueryService(store), db_url
    store.close()


@pytest.fixture()
def multi_queries(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'multi-graph.db'}"
    config = load_config(config_path=MULTI_REPO / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    yield QueryService(store)
    store.close()


def _chars(payload: object) -> int:
    return len(json.dumps(payload, default=str, separators=(",", ":")))


def test_compact_mcp_payloads_are_smaller_than_raw_queries(agent_queries, multi_queries) -> None:
    queries, _db = agent_queries
    impact_raw = queries.impact_of_diff("order-service", diff=ORDER_EVENTS_DIFF)
    impact = format_impact(impact_raw)
    orphans_raw = queries.find_orphan_boundaries()
    orphans = format_orphans(orphans_raw)
    flow_raw = queries.explain_flow("POST /orders")
    flow = format_flow(flow_raw)
    blast_raw = multi_queries.blast_radius("orders")
    blast = format_blast_radius(blast_raw, token_budget=32_000)
    trace_raw = multi_queries.trace_cross_repo("order-events")
    trace = format_trace(trace_raw, token_budget=32_000)

    assert _chars(impact) < _chars(impact_raw)
    assert _chars(orphans) < _chars(orphans_raw)
    assert _chars(flow) < _chars(flow_raw) * 0.75
    assert _chars(blast) < _chars(blast_raw)
    assert _chars(trace) < _chars(trace_raw)
    assert estimate_tokens(blast) < estimate_tokens(blast_raw) / 2
    assert estimate_tokens(trace) < estimate_tokens(trace_raw) / 2


def test_deduplicates_repeated_node_and_location_fields(agent_queries, multi_queries) -> None:
    queries, _db = agent_queries
    blast_raw = multi_queries.blast_radius("orders")
    blast = format_blast_radius(blast_raw, token_budget=32_000)
    node_ids = [node["id"] for node in blast["nodes"]]
    assert len(node_ids) == len(set(node_ids))
    assert "by_repo" not in blast
    assert "by_kind" not in blast
    assert blast_raw["by_repo"]
    assert blast_raw["by_kind"]

    trace = format_trace(multi_queries.trace_cross_repo("order-events"), token_budget=32_000)
    assert all(isinstance(hop["src"], str) and isinstance(hop["dst"], str) for hop in trace["hops"])
    node_ids = {node["id"] for node in trace["nodes"]}
    assert all(hop["src"] in node_ids and hop["dst"] in node_ids for hop in trace["hops"])

    orphans = format_orphans(queries.find_orphan_boundaries())
    dead = next(item for item in orphans["unconsumed_producers"] if item["name"] == "dead-letter-events")
    assert "locations" not in dead
    assert dead.get("file")
    assert "path" not in dead

    impact = format_impact(
        queries.impact_of_diff(
            "order-service",
            changed_files=["src/main/java/com/example/orders/OrderEvents.java"],
        )
    )
    changed = {item["path"] for item in impact["changed_files"]}
    assert all(node.get("kind") != "file" or node.get("path") not in changed for node in impact.get("touched_nodes") or [])
    topic = impact["touched_boundaries"]["kafka_topic"][0]
    assert "qualified_name" not in topic
    assert None not in topic.values()


def test_ranks_high_impact_items_first(agent_queries) -> None:
    queries, _db = agent_queries
    impact = format_impact(queries.impact_of_diff("order-service", diff=ORDER_EVENTS_DIFF))
    repos = impact["impacted_repos"]
    assert repos[0]["repo"] == "order-service"
    downstream = [item for item in repos if item["repo"] != "order-service"]
    risks = [item["risk"] for item in downstream]
    assert risks == sorted(risks, key=lambda risk: {"high": 0, "medium": 1, "low": 2}[risk])

    flow = format_flow(queries.explain_flow("POST /orders"), token_budget=32_000)
    assert flow["hops"][0]["step"] == 1
    steps = [hop["step"] for hop in flow["hops"]]
    assert steps == sorted(steps)


def test_token_budget_truncates_and_explains_omissions(multi_queries) -> None:
    raw = multi_queries.blast_radius("orders")
    compact_full = format_blast_radius(raw, token_budget=32_000)
    truncated = format_blast_radius(raw, token_budget=256)
    assert truncated["truncated"] is True
    assert truncated["token_budget"] == 256
    assert truncated["estimated_tokens"] <= 256 or truncated["omitted"]
    assert truncated["omitted"]
    assert "token_budget" in truncated["hint"]
    assert sum(truncated["omitted"].values()) > 0
    assert len(truncated.get("nodes") or []) < len(compact_full.get("nodes") or [])
    assert truncated["start"]["name"] == "orders"
    assert truncated["affected_repos"]

    raised = format_blast_radius(raw, token_budget=32_000)
    assert raised["truncated"] is False
    assert len(raised["nodes"]) >= len(truncated.get("nodes") or [])
    assert raised["estimated_tokens"] <= 32_000


def test_default_budget_is_applied(agent_queries) -> None:
    queries, _db = agent_queries
    impact = format_impact(queries.impact_of_diff("order-service", diff=ORDER_EVENTS_DIFF))
    assert impact["token_budget"] == DEFAULT_TOKEN_BUDGET
    assert impact["estimated_tokens"] <= DEFAULT_TOKEN_BUDGET
    flow = format_flow(queries.explain_flow("POST /orders"), token_budget=400)
    assert flow["token_budget"] == 400
    if flow["truncated"]:
        assert flow["omitted"]
        assert "Raise token_budget" in flow["hint"]
        assert "mermaid" in flow["omitted"] or "hops" in flow["omitted"]


def test_orphan_counts_survive_truncation(agent_queries) -> None:
    queries, _db = agent_queries
    raw = queries.find_orphan_boundaries()
    truncated = format_orphans(raw, token_budget=256)
    assert truncated["counts"] == raw["counts"]
    assert truncated["total"] == raw["total"]
    if truncated["truncated"]:
        assert truncated["omitted"]
        assert truncated["hint"]


@pytest.mark.asyncio
async def test_mcp_tools_enforce_token_budget(agent_queries) -> None:
    _queries, db_url = agent_queries
    configure_store(db_url, readonly=True)
    async with Client(mcp) as client:
        listed = {tool.name: tool for tool in await client.list_tools()}
        for name in (
            "list_repos",
            "search_symbols",
            "get_symbol_context",
            "list_boundaries",
            "trace_cross_repo",
            "blast_radius",
            "impact_of_diff",
            "find_orphan_boundaries",
            "explain_flow",
        ):
            schema = listed[name].inputSchema
            assert "token_budget" in schema["properties"]

        blast = await client.call_tool("blast_radius", {"name_or_id": "orders", "token_budget": 256})
        assert blast.data["truncated"] is True
        assert blast.data["omitted"]
        assert blast.data["hint"]
        assert blast.data["token_budget"] == 256

        bigger = await client.call_tool("blast_radius", {"name_or_id": "orders", "token_budget": 8000})
        assert len(bigger.data.get("nodes") or []) >= len(blast.data.get("nodes") or [])

        impact = await client.call_tool(
            "impact_of_diff",
            {
                "repo": "order-service",
                "changed_files": ["src/main/java/com/example/orders/OrderEvents.java"],
                "token_budget": 4000,
            },
        )
        assert impact.data["summary"]
        assert impact.data["estimated_tokens"] <= 4000
