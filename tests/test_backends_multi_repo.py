from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "backends-multi-repo"


def test_python_go_csharp_cross_repo_links(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        endpoints = store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)
        by_repo_path = {(node.repo, node.extra.get("method"), node.extra.get("path")) for node in endpoints}
        assert ("python-orders", "GET", "/api/orders") in by_repo_path
        assert ("python-orders", "POST", "/api/orders") in by_repo_path
        assert ("go-inventory", "GET", "/api/inventory/{}") in by_repo_path
        assert ("csharp-billing", "GET", "/api/Billing/{}") in by_repo_path

        tables = {node.qualified_name for node in store.list_nodes(kind=NodeKind.DB_TABLE)}
        assert "orders" in tables
        assert "inventory" in tables
        assert "billing" in tables

        topics = {node.name for node in store.list_nodes(kind=NodeKind.KAFKA_TOPIC)}
        assert "order-events" in topics

        http_calls = store.list_edges(kind=EdgeKind.HTTP_CALLS)
        assert http_calls
        call_repos = set()
        server_repos = set()
        for edge in http_calls:
            src = store.get_node(edge.src)
            dst = store.get_node(edge.dst)
            if src and src.repo:
                call_repos.add(src.repo)
            if dst and dst.repo:
                server_repos.add(dst.repo)
        assert "python-orders" in call_repos
        assert "csharp-billing" in call_repos
        assert "go-inventory" in server_repos
        assert "python-orders" in server_repos

        assert store.list_edges(kind=EdgeKind.SQL_READS)
        assert store.list_edges(kind=EdgeKind.KAFKA_PRODUCES)
        assert store.list_edges(kind=EdgeKind.KAFKA_CONSUMES)

        queries = QueryService(store)
        trace = queries.trace_cross_repo("GET /api/orders")
        assert "error" not in trace
        assert "python-orders" in trace["repos"]
        assert "csharp-billing" in trace["repos"]

        inventory_trace = queries.trace_cross_repo("GET /api/inventory/{}")
        assert "error" not in inventory_trace
        assert "go-inventory" in inventory_trace["repos"]
        assert "python-orders" in inventory_trace["repos"]

        orders_blast = queries.blast_radius("orders")
        orders_affected = set(orders_blast["affected_repos"])
        assert "python-orders" in orders_affected
        assert "csharp-billing" in orders_affected

        topic_blast = queries.blast_radius("order-events")
        topic_repos = set(topic_blast["affected_repos"])
        assert "python-orders" in topic_repos
        assert "csharp-billing" in topic_repos

        inventory_blast = queries.blast_radius("GET /api/inventory/{}")
        inventory_affected = set(inventory_blast["affected_repos"])
        assert "go-inventory" in inventory_affected
        assert "python-orders" in inventory_affected
    finally:
        store.close()
