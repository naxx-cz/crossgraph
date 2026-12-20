from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.bpmn import extract_bpmn
from crossgraph.extract.bpmn.code import default_bean_name, extract_bpmn_code
from crossgraph.extract.bpmn.xmlparse import (
    extract_bpmn_xml,
    extract_dmn_xml,
    parse_expression_bean,
)
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "bpmn-deep"


def _ctx(name: str, source: str | None = None) -> FileContext:
    path = FIXTURES / name
    text = source if source is not None else path.read_text(encoding="utf-8")
    return FileContext(
        repo="sample",
        repo_root=FIXTURES,
        path=path,
        relative_path=name,
        language=language_for_path(name),
        source=text,
        source_bytes=text.encode("utf-8"),
    )


def _names(extraction, kind: NodeKind) -> set[str]:
    return {node.name for node in extraction.nodes if node.kind == kind}


def _edge_dst_names(extraction, kind: EdgeKind, node_kind: NodeKind) -> set[str]:
    ids = {edge.dst for edge in extraction.edges if edge.kind == kind}
    return {node.name for node in extraction.nodes if node.id in ids and node.kind == node_kind}


def test_parse_expression_bean() -> None:
    assert parse_expression_bean("${orderPaymentDelegate}") == "orderPaymentDelegate"
    assert parse_expression_bean("${auditBean.record(execution)}") == "auditBean"
    assert parse_expression_bean("#{notifyDelegate}") == "notifyDelegate"
    assert parse_expression_bean("${execution}") == ""


def test_default_bean_name() -> None:
    assert default_bean_name("OrderPaymentDelegate") == "orderPaymentDelegate"
    assert default_bean_name("URLHandler") == "URLHandler"


def test_flowable_bpmn20_extracts_process_delegates_topics_messages_and_dmn() -> None:
    extraction = extract_bpmn_xml(_ctx("order-fulfillment.bpmn20.xml"))
    assert "order-fulfillment" in _names(extraction, NodeKind.BPMN_PROCESS)
    assert "risk-check" in _names(extraction, NodeKind.BPMN_PROCESS)
    assert "inventory-reserve" in _names(extraction, NodeKind.BPMN_TASK_TOPIC)
    assert "PaymentConfirmed" in _names(extraction, NodeKind.BPMN_MESSAGE)
    assert "OrderCancelled" in _names(extraction, NodeKind.BPMN_MESSAGE)
    assert "risk-scoring" in _names(extraction, NodeKind.DMN_DECISION)
    assert "legacy-risk" in _names(extraction, NodeKind.DMN_DECISION)
    assert any(edge.kind == EdgeKind.BPMN_DEFINES for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.BPMN_CALLS_PROCESS for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.BPMN_PUBLISHES_TASK for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.BPMN_RECEIVES_MESSAGE for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.BPMN_SENDS_MESSAGE for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.DMN_EVALUATES for edge in extraction.edges)
    process = next(node for node in extraction.nodes if node.name == "order-fulfillment")
    delegates = {item["ref"] for item in process.extra.get("pending_delegates") or []}
    assert "orderPaymentDelegate" in delegates
    assert "com.example.orders.ShipOrderDelegate" in delegates
    assert "auditBean" in delegates


def test_camunda7_and_activiti_bpmn() -> None:
    camunda = extract_bpmn_xml(_ctx("camunda-order.bpmn"))
    assert "camunda-order" in _names(camunda, NodeKind.BPMN_PROCESS)
    assert "payment-charge" in _names(camunda, NodeKind.BPMN_TASK_TOPIC)
    process = next(node for node in camunda.nodes if node.name == "camunda-order")
    delegates = {item["ref"] for item in process.extra.get("pending_delegates") or []}
    assert "com.example.camunda.PayDelegate" in delegates
    assert "notifyDelegate" in delegates
    assert "risk-scoring" in _edge_dst_names(camunda, EdgeKind.DMN_EVALUATES, NodeKind.DMN_DECISION)

    activiti = extract_bpmn_xml(_ctx("activiti-order.bpmn"))
    assert "activiti-order" in _names(activiti, NodeKind.BPMN_PROCESS)
    assert "activiti-work" in _names(activiti, NodeKind.BPMN_TASK_TOPIC)
    process = next(node for node in activiti.nodes if node.name == "activiti-order")
    delegates = {item["ref"] for item in process.extra.get("pending_delegates") or []}
    assert "com.example.activiti.PayDelegate" in delegates
    assert "activitiNotifyDelegate" in delegates


def test_zeebe_bpmn_job_type_called_process_and_decision() -> None:
    extraction = extract_bpmn_xml(_ctx("zeebe-payment.bpmn"))
    assert "payment-settlement" in _names(extraction, NodeKind.BPMN_PROCESS)
    assert "payment-charge" in _names(extraction, NodeKind.BPMN_TASK_TOPIC)
    assert "PaymentConfirmed" in _names(extraction, NodeKind.BPMN_MESSAGE)
    called = [
        edge
        for edge in extraction.edges
        if edge.kind == EdgeKind.BPMN_CALLS_PROCESS
    ]
    assert called
    assert "risk-scoring" in _edge_dst_names(extraction, EdgeKind.DMN_EVALUATES, NodeKind.DMN_DECISION)
    assert any(edge.kind == EdgeKind.BPMN_RECEIVES_MESSAGE for edge in extraction.edges)


def test_dmn_decisions_and_information_requirements() -> None:
    extraction = extract_dmn_xml(_ctx("risk-scoring.dmn"))
    assert {"risk-scoring", "customer-profile", "legacy-risk"} <= _names(extraction, NodeKind.DMN_DECISION)
    assert any(edge.kind == EdgeKind.DMN_DEFINES for edge in extraction.edges)
    evaluates = [edge for edge in extraction.edges if edge.kind == EdgeKind.DMN_EVALUATES]
    assert evaluates
    required = {
        node.name
        for node in extraction.nodes
        if node.id in {edge.dst for edge in evaluates} and node.kind == NodeKind.DMN_DECISION
    }
    assert "customer-profile" in required


def test_java_flowable_and_camunda_code() -> None:
    payment = extract_bpmn_code(_ctx("OrderPaymentDelegate.java"))
    bean_nodes = [node for node in payment.nodes if node.name == "OrderPaymentDelegate"]
    assert bean_nodes
    assert "orderPaymentDelegate" in (bean_nodes[0].extra.get("bean_names") or [])
    assert bean_nodes[0].extra.get("fqcn") == "com.example.orders.OrderPaymentDelegate"

    ship = extract_bpmn_code(_ctx("ShipOrderDelegate.java"))
    ship_node = next(node for node in ship.nodes if node.name == "ShipOrderDelegate")
    assert "shipOrderDelegate" in (ship_node.extra.get("bean_names") or [])

    workflow = extract_bpmn_code(_ctx("OrderWorkflowService.java"))
    assert "order-fulfillment" in _edge_dst_names(workflow, EdgeKind.BPMN_STARTS_PROCESS, NodeKind.BPMN_PROCESS)
    assert "PaymentConfirmed" in _edge_dst_names(workflow, EdgeKind.BPMN_SENDS_MESSAGE, NodeKind.BPMN_MESSAGE)
    assert "OrderCancelled" in _names(workflow, NodeKind.BPMN_MESSAGE)

    camunda = extract_bpmn_code(_ctx("CamundaPaymentWorker.java"))
    assert "payment-charge" in _edge_dst_names(camunda, EdgeKind.BPMN_HANDLES_TASK, NodeKind.BPMN_TASK_TOPIC)
    assert "inventory-reserve" in _names(camunda, NodeKind.BPMN_TASK_TOPIC)

    flowable = extract_bpmn_code(_ctx("FlowableInventoryWorker.java"))
    assert "inventory-reserve" in _edge_dst_names(flowable, EdgeKind.BPMN_HANDLES_TASK, NodeKind.BPMN_TASK_TOPIC)

    dmn = extract_bpmn_code(_ctx("RiskDecisionClient.java"))
    assert "risk-scoring" in _edge_dst_names(dmn, EdgeKind.DMN_EVALUATES, NodeKind.DMN_DECISION)

    kotlin = extract_bpmn_code(_ctx("PaymentDelegate.kt"))
    kotlin_node = next(node for node in kotlin.nodes if node.name == "KotlinPaymentDelegate")
    assert "kotlinPaymentDelegate" in (kotlin_node.extra.get("bean_names") or [])


def test_zeebe_clients_across_languages() -> None:
    java = extract_bpmn_code(_ctx("ZeebePaymentWorker.java"))
    assert "payment-charge" in _edge_dst_names(java, EdgeKind.BPMN_HANDLES_TASK, NodeKind.BPMN_TASK_TOPIC)
    assert "shipping-label" in _names(java, NodeKind.BPMN_TASK_TOPIC)
    assert "payment-settlement" in _edge_dst_names(java, EdgeKind.BPMN_STARTS_PROCESS, NodeKind.BPMN_PROCESS)
    assert "PaymentConfirmed" in _edge_dst_names(java, EdgeKind.BPMN_SENDS_MESSAGE, NodeKind.BPMN_MESSAGE)
    assert "risk-scoring" in _edge_dst_names(java, EdgeKind.DMN_EVALUATES, NodeKind.DMN_DECISION)

    js = extract_bpmn_code(_ctx("zeebe-worker.js"))
    assert "payment-charge" in _names(js, NodeKind.BPMN_TASK_TOPIC)
    assert "payment-settlement" in _names(js, NodeKind.BPMN_PROCESS)
    assert "PaymentConfirmed" in _names(js, NodeKind.BPMN_MESSAGE)

    python = extract_bpmn_code(_ctx("zeebe_worker.py"))
    assert "payment-charge" in _names(python, NodeKind.BPMN_TASK_TOPIC)
    assert "payment-settlement" in _names(python, NodeKind.BPMN_PROCESS)
    assert "PaymentConfirmed" in _names(python, NodeKind.BPMN_MESSAGE)

    go = extract_bpmn_code(_ctx("zeebe_worker.go"))
    assert "payment-charge" in _names(go, NodeKind.BPMN_TASK_TOPIC)
    assert "payment-settlement" in _names(go, NodeKind.BPMN_PROCESS)
    assert "PaymentConfirmed" in _names(go, NodeKind.BPMN_MESSAGE)


def test_pipeline_extracts_bpmn_and_dmn_files() -> None:
    bpmn = extract_file(_ctx("order-fulfillment.bpmn20.xml"))
    dmn = extract_file(_ctx("risk-scoring.dmn"))
    dispatched = extract_bpmn(_ctx("zeebe-payment.bpmn"))
    assert any(node.kind == NodeKind.BPMN_PROCESS for node in bpmn.nodes)
    assert any(node.kind == NodeKind.DMN_DECISION for node in dmn.nodes)
    assert any(node.kind == NodeKind.BPMN_TASK_TOPIC for node in dispatched.nodes)
