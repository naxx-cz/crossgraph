from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

MULTI = Path(__file__).parent / "fixtures" / "multi-repo"
AGENT = Path(__file__).parent / "fixtures" / "agent-tools-multi-repo"


def _scan(fixture: Path, tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / (fixture.name + '.db')}"
    config = load_config(config_path=fixture / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    return QueryService(store), store


def test_orphans_ignore_phantom_spring_mappings_and_go_client_routes(tmp_path: Path) -> None:
    queries, store = _scan(MULTI, tmp_path)
    try:
        endpoints = {(node.repo, node.name) for node in store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)}
        assert ("order-service", "ANY /api/orders/api/orders") not in endpoints
        assert ("fulfillment", "GET /api/inventory/sku-1") not in endpoints
        result = queries.find_orphan_boundaries()
        uncalled = {item["name"] for item in result["uncalled_endpoints"]}
        unresolved = {item["name"] for item in result["unresolved_clients"]}
        unconsumed = {item["name"] for item in result["unconsumed_producers"]}
        assert "ANY /api/orders/api/orders" not in uncalled
        assert "GET /api/inventory/sku-1" not in uncalled
        assert "GET /api/inventory/sku-1" not in unresolved
        assert "GET /api/inventory/{}" not in uncalled
        assert "orders.exchange" not in unconsumed
        assert "POST /api/inventory/{}" in uncalled
    finally:
        store.close()


def test_agent_orphans_keep_true_dangling_contracts(tmp_path: Path) -> None:
    queries, store = _scan(AGENT, tmp_path)
    try:
        endpoints = {node.name for node in store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)}
        assert "ANY /orders/orders" not in endpoints
        result = queries.find_orphan_boundaries()
        uncalled = {item["name"] for item in result["uncalled_endpoints"]}
        unresolved = {item["name"] for item in result["unresolved_clients"]}
        unconsumed = {item["name"] for item in result["unconsumed_producers"]}
        assert "ANY /orders/orders" not in uncalled
        assert "POST /orders" not in uncalled
        assert "GET /missing-endpoint" in unresolved
        assert "dead-letter-events" in unconsumed
    finally:
        store.close()
