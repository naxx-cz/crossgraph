from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

MULTI = Path(__file__).parent / "fixtures" / "multi-repo"
AGENT = Path(__file__).parent / "fixtures" / "agent-tools-multi-repo"


def _queries(fixture: Path, tmp_path: Path) -> tuple[QueryService, object]:
    db_url = f"sqlite:///{tmp_path / (fixture.name + '.db')}"
    config = load_config(config_path=fixture / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    return QueryService(store), store


def test_explain_flow_does_not_attribute_shared_kafka_topic_to_a_consumer_repo(tmp_path: Path) -> None:
    queries, store = _queries(MULTI, tmp_path)
    try:
        flow = queries.explain_flow("POST /api/orders", direction="downstream", max_depth=6)
        kafka_hops = [hop for hop in flow["hops"] if hop["edge_type"] in {"KAFKA_PRODUCES", "KAFKA_CONSUMES"}]
        assert kafka_hops
        produce = next(hop for hop in kafka_hops if hop["edge_type"] == "KAFKA_PRODUCES")
        assert produce["to_node"] == "order-events"
        assert produce["boundary"] == "order-events"
        assert produce["from_repo"] == "order-service"
        assert produce["to_repo"] in {None, "order-service"}
        consume = next(hop for hop in kafka_hops if hop["edge_type"] == "KAFKA_CONSUMES")
        assert consume["from_node"] == "order-events"
        assert consume["from_repo"] in {None, consume["to_repo"]}
        started = queries.explain_flow("order-events", direction="downstream", max_depth=4)
        consume_hops = [hop for hop in started["hops"] if hop["edge_type"] == "KAFKA_CONSUMES"]
        assert consume_hops
        assert all(hop["from_node"] == "order-events" for hop in consume_hops)
        consumer_repos = {hop["to_repo"] for hop in consume_hops}
        assert "fulfillment" in consumer_repos or "inventory-service" in consumer_repos
        assert all(hop["from_repo"] in {None, hop["to_repo"]} for hop in consume_hops)
    finally:
        store.close()


def test_explain_flow_does_not_stitch_unrelated_nodes_inside_one_repo(tmp_path: Path) -> None:
    queries, store = _queries(MULTI, tmp_path)
    try:
        flow = queries.explain_flow("createOrder", direction="downstream", max_depth=6)
        intra = [hop for hop in flow["hops"] if hop["edge_type"] == "INTRA_REPO"]
        destinations = {(hop["from_node"], hop["to_node"]) for hop in intra}
        assert ("createOrder", "listOrders") not in destinations
        assert ("createOrder", "package.json") not in destinations
        assert ("createOrder", "getOrder") not in destinations
        frontend_intra = [
            hop
            for hop in intra
            if hop.get("from_repo") == "frontend" and hop.get("to_repo") == "frontend"
        ]
        assert not any(hop["to_node"] in {"listOrders", "getOrder", "package.json"} for hop in frontend_intra)

        orders = queries.explain_flow("POST /api/orders", direction="downstream", max_depth=6)
        order_intra = [hop for hop in orders["hops"] if hop["edge_type"] == "INTRA_REPO"]
        assert not any(hop["to_node"] == "V1__orders.sql" for hop in order_intra)
        inventory = queries.explain_flow("GET /api/inventory/{}", direction="downstream", max_depth=4)
        assert not any(
            hop["edge_type"] == "INTRA_REPO" and hop["to_node"] == "001_inventory.sql"
            for hop in inventory["hops"]
        )
        assert any(hop["edge_type"] == "KAFKA_PRODUCES" for hop in orders["hops"])
    finally:
        store.close()


def test_agent_flow_keeps_runtime_kafka_path_without_migration_stitch(tmp_path: Path) -> None:
    queries, store = _queries(AGENT, tmp_path)
    try:
        flow = queries.explain_flow("POST /orders", direction="downstream", max_depth=6)
        assert any(hop["to_node"] == "order-events" or hop["from_node"] == "order-events" for hop in flow["hops"])
        produce = next(hop for hop in flow["hops"] if hop["edge_type"] == "KAFKA_PRODUCES" and hop["to_node"] == "order-events")
        assert produce["from_repo"] == "order-service"
        assert produce["to_repo"] in {None, "order-service"}
        assert not any(
            hop["edge_type"] == "INTRA_REPO" and hop["to_node"] == "V1__orders.sql" for hop in flow["hops"]
        )
        assert "fulfillment-worker" in flow["repos_involved"]
    finally:
        store.close()
