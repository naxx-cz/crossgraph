"""Shared helpers for emitting BPMN and DMN boundary nodes and edges."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.ids import (
    bpmn_message_id,
    bpmn_process_id,
    bpmn_task_topic_id,
    dmn_decision_id,
    file_id,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def owner_id(ctx: FileContext) -> str:
    return file_id(ctx.repo, ctx.relative_path)


def add_bpmn_process(
    result: Extraction,
    process_id: str,
    *,
    name: str | None = None,
    extra: dict | None = None,
) -> Node | None:
    process_id = process_id.strip()
    if not process_id:
        return None
    display = (name or process_id).strip() or process_id
    node = Node(
        id=bpmn_process_id(process_id),
        kind=NodeKind.BPMN_PROCESS,
        name=process_id,
        qualified_name=process_id,
        extra={"process_id": process_id, "process_name": display, **(extra or {})},
    )
    result.nodes.append(node)
    return node


def add_bpmn_topic(
    result: Extraction,
    topic: str,
    extra: dict | None = None,
) -> Node | None:
    topic = topic.strip()
    if not topic:
        return None
    node = Node(
        id=bpmn_task_topic_id(topic),
        kind=NodeKind.BPMN_TASK_TOPIC,
        name=topic,
        qualified_name=topic,
        extra={"topic": topic, **(extra or {})},
    )
    result.nodes.append(node)
    return node


def add_bpmn_message(
    result: Extraction,
    name: str,
    extra: dict | None = None,
) -> Node | None:
    name = name.strip()
    if not name:
        return None
    node = Node(
        id=bpmn_message_id(name),
        kind=NodeKind.BPMN_MESSAGE,
        name=name,
        qualified_name=name,
        extra={"message": name, **(extra or {})},
    )
    result.nodes.append(node)
    return node


def add_dmn_decision(
    result: Extraction,
    decision_id: str,
    *,
    name: str | None = None,
    extra: dict | None = None,
) -> Node | None:
    decision_id = decision_id.strip()
    if not decision_id:
        return None
    display = (name or decision_id).strip() or decision_id
    node = Node(
        id=dmn_decision_id(decision_id),
        kind=NodeKind.DMN_DECISION,
        name=decision_id,
        qualified_name=decision_id,
        extra={"decision_id": decision_id, "decision_name": display, **(extra or {})},
    )
    result.nodes.append(node)
    return node


def add_edge(
    result: Extraction,
    src: str,
    dst: str,
    kind: EdgeKind,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    payload = {"line": line} if line is not None else {}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=src, dst=dst, kind=kind, extra=payload))


def define_process(
    result: Extraction,
    ctx: FileContext,
    process_id: str,
    *,
    name: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> Node | None:
    node = add_bpmn_process(result, process_id, name=name, extra=extra)
    if node is None:
        return None
    add_edge(result, owner_id(ctx), node.id, EdgeKind.BPMN_DEFINES, line=line, extra=extra)
    return node


def define_message(
    result: Extraction,
    ctx: FileContext,
    name: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> Node | None:
    node = add_bpmn_message(result, name, extra=extra)
    if node is None:
        return None
    add_edge(result, owner_id(ctx), node.id, EdgeKind.BPMN_DEFINES, line=line, extra=extra)
    return node


def define_decision(
    result: Extraction,
    ctx: FileContext,
    decision_id: str,
    *,
    name: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> Node | None:
    node = add_dmn_decision(result, decision_id, name=name, extra=extra)
    if node is None:
        return None
    add_edge(result, owner_id(ctx), node.id, EdgeKind.DMN_DEFINES, line=line, extra=extra)
    return node


def link_process_call(
    result: Extraction,
    src_process: str,
    called_process: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    src = add_bpmn_process(result, src_process)
    dst = add_bpmn_process(result, called_process)
    if src is None or dst is None:
        return
    add_edge(result, src.id, dst.id, EdgeKind.BPMN_CALLS_PROCESS, line=line, extra=extra)


def publish_task(
    result: Extraction,
    process_id: str,
    topic: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    process = add_bpmn_process(result, process_id)
    topic_node = add_bpmn_topic(result, topic, extra=extra)
    if process is None or topic_node is None:
        return
    add_edge(result, process.id, topic_node.id, EdgeKind.BPMN_PUBLISHES_TASK, line=line, extra=extra)


def handle_task(
    result: Extraction,
    owners: list[str],
    topic: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    topic_node = add_bpmn_topic(result, topic, extra=extra)
    if topic_node is None:
        return
    for owner in owners:
        add_edge(result, owner, topic_node.id, EdgeKind.BPMN_HANDLES_TASK, line=line, extra=extra)


def start_process(
    result: Extraction,
    owners: list[str],
    process_id: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    process = add_bpmn_process(result, process_id, extra=extra)
    if process is None:
        return
    for owner in owners:
        add_edge(result, owner, process.id, EdgeKind.BPMN_STARTS_PROCESS, line=line, extra=extra)


def send_message(
    result: Extraction,
    owners: list[str],
    name: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    message = add_bpmn_message(result, name, extra=extra)
    if message is None:
        return
    for owner in owners:
        add_edge(result, owner, message.id, EdgeKind.BPMN_SENDS_MESSAGE, line=line, extra=extra)


def receive_message(
    result: Extraction,
    owners: list[str],
    name: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    message = add_bpmn_message(result, name, extra=extra)
    if message is None:
        return
    for owner in owners:
        add_edge(result, owner, message.id, EdgeKind.BPMN_RECEIVES_MESSAGE, line=line, extra=extra)


def evaluate_decision(
    result: Extraction,
    owners: list[str],
    decision_id: str,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    decision = add_dmn_decision(result, decision_id, extra=extra)
    if decision is None:
        return
    for owner in owners:
        add_edge(result, owner, decision.id, EdgeKind.DMN_EVALUATES, line=line, extra=extra)
