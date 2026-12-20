from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "bpmn-multi-repo"


def test_bpmn_dmn_cross_repo_links_trace_and_blast_radius(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        processes = {node.name: node for node in store.list_nodes(kind=NodeKind.BPMN_PROCESS)}
        assert "order-fulfillment" in processes
        assert "risk-check" in processes
        assert "payment-settlement" in processes

        topics = {node.name for node in store.list_nodes(kind=NodeKind.BPMN_TASK_TOPIC)}
        assert "inventory-reserve" in topics
        assert "payment-charge" in topics

        messages = {node.name for node in store.list_nodes(kind=NodeKind.BPMN_MESSAGE)}
        assert "PaymentConfirmed" in messages

        decisions = {node.name for node in store.list_nodes(kind=NodeKind.DMN_DECISION)}
        assert "risk-scoring" in decisions
        assert "customer-profile" in decisions

        delegates = store.list_edges(kind=EdgeKind.BPMN_DELEGATES_TO)
        assert delegates
        delegate_targets = {
            store.get_node(edge.dst).name
            for edge in delegates
            if store.get_node(edge.dst)
        }
        assert "OrderPaymentDelegate" in delegate_targets
        assert "ShipOrderDelegate" in delegate_targets
        delegate_repos = {
            store.get_node(edge.dst).repo
            for edge in delegates
            if store.get_node(edge.dst)
        }
        assert "spring-workers" in delegate_repos

        starts = store.list_edges(kind=EdgeKind.BPMN_STARTS_PROCESS)
        start_repos = {
            store.get_node(edge.src).repo
            for edge in starts
            if store.get_node(edge.src) and edge.dst == processes["order-fulfillment"].id
        }
        assert "spring-workers" in start_repos

        handles = store.list_edges(kind=EdgeKind.BPMN_HANDLES_TASK)
        handle_repos = {
            store.get_node(edge.src).repo
            for edge in handles
            if store.get_node(edge.src)
        }
        assert "spring-workers" in handle_repos
        assert "zeebe-payments" in handle_repos

        calls = store.list_edges(kind=EdgeKind.BPMN_CALLS_PROCESS)
        assert calls
        evaluates = store.list_edges(kind=EdgeKind.DMN_EVALUATES)
        assert evaluates
        defines = store.list_edges(kind=EdgeKind.BPMN_DEFINES)
        dmn_defines = store.list_edges(kind=EdgeKind.DMN_DEFINES)
        assert defines and dmn_defines

        queries = QueryService(store)
        process_boundaries = queries.list_boundaries(kind=NodeKind.BPMN_PROCESS)
        assert any(item["name"] == "order-fulfillment" for item in process_boundaries)
        decision_boundaries = queries.list_boundaries(kind="dmn_decision")
        assert any(item["name"] == "risk-scoring" for item in decision_boundaries)
        topic_boundaries = queries.list_boundaries(kind=NodeKind.BPMN_TASK_TOPIC)
        assert any(item["name"] == "payment-charge" for item in topic_boundaries)

        process_trace = queries.trace_cross_repo("order-fulfillment")
        assert "error" not in process_trace
        assert "flowable-orders" in process_trace["repos"]
        assert "spring-workers" in process_trace["repos"]

        topic_trace = queries.trace_cross_repo("payment-charge")
        assert "zeebe-payments" in topic_trace["repos"]

        delegate_blast = queries.blast_radius("OrderPaymentDelegate")
        delegate_affected = set(delegate_blast["affected_repos"])
        assert "spring-workers" in delegate_affected
        assert "flowable-orders" in delegate_affected
        process_names = {
            node["name"]
            for node in delegate_blast["nodes"]
            if node["kind"] == NodeKind.BPMN_PROCESS
        }
        assert "order-fulfillment" in process_names
        caller_names = {node["name"] for node in delegate_blast["nodes"]}
        assert "OrderWorkflowService" in caller_names or "start" in caller_names

        decision_blast = queries.blast_radius("risk-scoring")
        decision_affected = set(decision_blast["affected_repos"])
        assert "flowable-orders" in decision_affected
        assert "spring-workers" in decision_affected or "zeebe-payments" in decision_affected
        decision_processes = {
            node["name"]
            for node in decision_blast["nodes"]
            if node["kind"] == NodeKind.BPMN_PROCESS
        }
        assert "order-fulfillment" in decision_processes or "payment-settlement" in decision_processes
    finally:
        store.close()
