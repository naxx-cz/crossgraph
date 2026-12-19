from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "infra-multi-repo"


def test_migrations_and_infra_cross_repo_links(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        tables = {node.qualified_name for node in store.list_nodes(kind=NodeKind.DB_TABLE)}
        assert "orders" in tables
        assert "order_items" in tables
        assert "inventory" in tables
        assert "inventory_reservations" in tables
        assert "products" in tables
        assert "categories" in tables
        assert "catalog_items" in tables
        assert "catalog_products" in tables

        refs = store.list_edges(kind=EdgeKind.SQL_REFERENCES)
        assert refs
        defines = store.list_edges(kind=EdgeKind.SQL_DEFINES)
        assert defines

        k8s = {node.name for node in store.list_nodes(kind=NodeKind.K8S_SERVICE)}
        assert "order-service" in k8s
        infra = {node.name for node in store.list_nodes(kind=NodeKind.INFRA_SERVICE)}
        assert "inventory-service" in infra or "order-service" in infra
        assert store.list_edges(kind=EdgeKind.DEPENDS_ON)

        endpoints = store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)
        by_repo_path = {(node.repo, node.extra.get("method"), node.extra.get("path")) for node in endpoints}
        assert ("order-service", "GET", "/api/health") in by_repo_path
        assert ("inventory-service", "GET", "/api/health") in by_repo_path

        http_calls = store.list_edges(kind=EdgeKind.HTTP_CALLS)
        assert http_calls
        health_targets: dict[str, set[str]] = {"ORDER_SERVICE_URL": set(), "INVENTORY_URL": set()}
        gateway_health_servers: set[str] = set()
        for edge in http_calls:
            src = store.get_node(edge.src)
            dst = store.get_node(edge.dst)
            if src is None or dst is None:
                continue
            if src.repo != "gateway" or dst.extra.get("path") != "/api/health":
                continue
            if dst.repo:
                gateway_health_servers.add(dst.repo)
            key = str(edge.extra.get("config_key") or src.extra.get("config_key") or "")
            if key in health_targets and dst.repo:
                health_targets[key].add(dst.repo)
        assert "order-service" in gateway_health_servers
        assert "inventory-service" in gateway_health_servers
        if health_targets["ORDER_SERVICE_URL"]:
            assert health_targets["ORDER_SERVICE_URL"] == {"order-service"}
        if health_targets["INVENTORY_URL"]:
            assert health_targets["INVENTORY_URL"] == {"inventory-service"}

        queries = QueryService(store)
        order_trace = queries.trace_cross_repo("GET /api/orders")
        assert "error" not in order_trace
        assert "order-service" in order_trace["repos"]
        assert "gateway" in order_trace["repos"]

        health_trace = queries.trace_cross_repo("GET /api/health")
        assert "error" not in health_trace
        assert "gateway" in health_trace["repos"]

        orders_blast = queries.blast_radius("orders")
        assert "order-service" in orders_blast["affected_repos"]

        items_blast = queries.blast_radius("order_items")
        assert "order-service" in items_blast["affected_repos"]

        inventory_blast = queries.blast_radius("inventory")
        assert "inventory-service" in inventory_blast["affected_repos"]

        products_blast = queries.blast_radius("products")
        assert "catalog-service" in products_blast["affected_repos"]

        service_blast = queries.blast_radius("order-service")
        assert "error" not in service_blast

        boundaries = queries.list_boundaries(kind=NodeKind.K8S_SERVICE)
        assert any(item["name"] == "order-service" for item in boundaries)
    finally:
        store.close()
