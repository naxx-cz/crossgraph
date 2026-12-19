from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "web-multi-repo"


def test_openapi_web_and_jvm_cross_repo_links(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        endpoints = store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)
        by_repo_path = {(node.repo, node.extra.get("method"), node.extra.get("path")) for node in endpoints}
        assert ("contracts", "GET", "/api/orders") in by_repo_path
        assert ("nest-orders", "GET", "/api/orders") in by_repo_path
        assert ("next-bff", "GET", "/api/orders") in by_repo_path
        assert ("express-gateway", "GET", "/api/gateway/orders") in by_repo_path
        assert ("quarkus-inventory", "GET", "/api/inventory/{}") in by_repo_path

        openapi_defines = store.list_edges(kind=EdgeKind.OPENAPI_DEFINES)
        assert openapi_defines
        contract_ids = {
            node.id
            for node in endpoints
            if node.repo == "contracts" and node.extra.get("path") == "/api/orders" and node.extra.get("method") == "GET"
        }
        assert contract_ids
        define_repos = {
            store.get_node(edge.src).repo
            for edge in openapi_defines
            if store.get_node(edge.src) and edge.dst in contract_ids
        }
        assert "contracts" in define_repos
        assert "nest-orders" in define_repos or "next-bff" in define_repos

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
        assert "react-frontend" in call_repos
        assert "angular-admin" in call_repos
        assert "nest-orders" in server_repos or "contracts" in server_repos
        assert "quarkus-inventory" in server_repos or "contracts" in server_repos

        queries = QueryService(store)
        trace = queries.trace_cross_repo("GET /api/orders")
        assert "error" not in trace
        assert "contracts" in trace["repos"]
        assert "nest-orders" in trace["repos"] or "next-bff" in trace["repos"]
        assert "react-frontend" in trace["repos"] or "angular-admin" in trace["repos"]

        blast = queries.blast_radius("GET /api/orders")
        affected = set(blast["affected_repos"])
        assert "contracts" in affected
        assert "nest-orders" in affected
        assert "react-frontend" in affected or "angular-admin" in affected

        inventory_blast = queries.blast_radius("GET /api/inventory/{}")
        inventory_affected = set(inventory_blast["affected_repos"])
        assert "quarkus-inventory" in inventory_affected
        assert "contracts" in inventory_affected
        assert "nest-orders" in inventory_affected

        board_blast = queries.blast_radius("OrderBoard")
        board_affected = set(board_blast["affected_repos"])
        assert "react-frontend" in board_affected
        assert "nest-orders" in board_affected or "contracts" in board_affected
    finally:
        store.close()
