from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp import Client

from crossgraph.config import load_config
from crossgraph.mcp_server import configure_store, mcp
from crossgraph.scanner import scan_workspace


@pytest.mark.asyncio
async def test_mcp_tools_after_scan(tmp_path: Path, multi_repo_root: Path) -> None:
    db_path = tmp_path / "graph.db"
    db_url = f"sqlite:///{db_path}"
    config = load_config(config_path=multi_repo_root / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_store(db_url, readonly=True)

    async with Client(mcp) as client:
        tools = await client.list_tools()
        names = {tool.name for tool in tools}
        assert {
            "list_repos",
            "search_symbols",
            "get_symbol_context",
            "list_boundaries",
            "trace_cross_repo",
            "blast_radius",
            "impact_of_diff",
            "find_orphan_boundaries",
            "explain_flow",
        } <= names

        repos = await client.call_tool("list_repos", {})
        repo_payload = repos.data["items"]
        assert len(repo_payload) == 4
        assert repos.data["truncated"] is False

        search = await client.call_tool("search_symbols", {"query": "OrderController"})
        assert any(item["name"] == "OrderController" for item in search.data["items"])

        context = await client.call_tool("get_symbol_context", {"name_or_id": "get_inventory"})
        assert context.data["node"]["name"] == "get_inventory"

        boundaries = await client.call_tool("list_boundaries", {"kind": "kafka_topic"})
        assert any(item["name"] == "order-events" for item in boundaries.data["items"])

        trace = await client.call_tool("trace_cross_repo", {"name_or_id": "order-events"})
        assert "order-service" in trace.data["repos"]
        assert trace.data["hops"]
        assert isinstance(trace.data["hops"][0]["src"], str)

        blast = await client.call_tool("blast_radius", {"name_or_id": "orders"})
        assert "order-service" in blast.data["affected_repos"]
        assert blast.data["estimated_tokens"] <= blast.data["token_budget"]
