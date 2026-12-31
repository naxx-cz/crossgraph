"""BPMN 2.0 and DMN XML parsers using ElementTree."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.bpmn.emit import (
    define_decision,
    define_message,
    define_process,
    evaluate_decision,
    link_process_call,
    publish_task,
    receive_message,
    send_message,
)
from crossgraph.extract.xmlsafe import XML_PARSE_ERRORS, parse_xml
from crossgraph.ids import bpmn_process_id, dmn_decision_id, file_id
from crossgraph.models import EdgeKind

EXPRESSION_BEAN = re.compile(r"[#$]\{\s*([A-Za-z_][\w]*)")
SKIP_BEANS = frozenset(
    {
        "execution",
        "task",
        "authenticatedUserId",
        "true",
        "false",
        "null",
        "empty",
        "now",
        "date",
    }
)
DELEGATE_TAGS = {
    "serviceTask",
    "sendTask",
    "scriptTask",
    "businessRuleTask",
    "userTask",
    "receiveTask",
    "manualTask",
    "executionListener",
    "taskListener",
}
SEND_EVENT_TAGS = {"intermediateThrowEvent", "endEvent", "sendTask"}
RECEIVE_EVENT_TAGS = {
    "startEvent",
    "intermediateCatchEvent",
    "boundaryEvent",
    "receiveTask",
}
CLASS_ATTRS = ("class",)
DELEGATE_ATTRS = ("delegateExpression",)
EXPRESSION_ATTRS = ("expression",)
TOPIC_ATTRS = ("topic",)
DECISION_ATTRS = ("decisionRef",)


def extract_bpmn_xml(ctx: FileContext) -> Extraction:
    result = Extraction()
    root = _parse_xml(ctx.source)
    if root is None:
        return result
    if not _looks_like_bpmn(root, ctx):
        return result

    messages = _collect_named(root, "message")
    signals = _collect_named(root, "signal")
    for message_id, message_name, line in messages.values():
        define_message(
            result,
            ctx,
            message_name,
            line=line,
            extra={"message_id": message_id, "kind": "message"},
        )
    for signal_id, signal_name, line in signals.values():
        define_message(
            result,
            ctx,
            signal_name,
            line=line,
            extra={"signal_id": signal_id, "kind": "signal"},
        )

    processes = [element for element in root.iter() if _local(element.tag) == "process"]
    for process in processes:
        process_id = (process.attrib.get("id") or "").strip()
        if not process_id:
            continue
        process_name = (process.attrib.get("name") or process_id).strip()
        line = _line_of(ctx.source, process_id)
        delegates: list[dict[str, str]] = []
        define_process(
            result,
            ctx,
            process_id,
            name=process_name,
            line=line,
            extra={"engine": _engine_hint(ctx.source)},
        )
        _extract_process_body(
            result,
            ctx,
            process,
            process_id,
            messages,
            signals,
            delegates,
        )
        if delegates:
            # Attach pending delegate refs to the DEFINES edge so the linker can
            # resolve Spring beans and Java/Kotlin classes across repositories.
            for edge in result.edges:
                if (
                    edge.kind == EdgeKind.BPMN_DEFINES
                    and edge.dst == bpmn_process_id(process_id)
                    and edge.src == file_id(ctx.repo, ctx.relative_path)
                ):
                    existing = list(edge.extra.get("delegates") or [])
                    existing.extend(delegates)
                    edge.extra["delegates"] = _unique_delegates(existing)
                    break
            unique = _unique_delegates(delegates)
            for node in result.nodes:
                if node.id == bpmn_process_id(process_id):
                    node.extra["pending_delegates"] = unique
    return result


def extract_dmn_xml(ctx: FileContext) -> Extraction:
    result = Extraction()
    root = _parse_xml(ctx.source)
    if root is None:
        return result
    if not _looks_like_dmn(root, ctx):
        return result

    decisions: dict[str, str] = {}
    for element in root.iter():
        if _local(element.tag) != "decision":
            continue
        decision_id = (element.attrib.get("id") or "").strip()
        if not decision_id:
            continue
        name = (element.attrib.get("name") or decision_id).strip()
        decisions[decision_id] = name
        define_decision(
            result,
            ctx,
            decision_id,
            name=name,
            line=_line_of(ctx.source, decision_id),
        )

    for element in root.iter():
        if _local(element.tag) != "decision":
            continue
        decision_id = (element.attrib.get("id") or "").strip()
        if not decision_id:
            continue
        for child in element.iter():
            if _local(child.tag) != "requiredDecision":
                continue
            href = (child.attrib.get("href") or "").strip()
            required = href[1:] if href.startswith("#") else href
            required = required.strip()
            if not required or required == decision_id:
                continue
            evaluate_decision(
                result,
                [dmn_decision_id(decision_id)],
                required,
                line=_line_of(ctx.source, required),
                extra={"information_requirement": True},
            )
    return result


def parse_expression_bean(value: str) -> str:
    match = EXPRESSION_BEAN.search(value or "")
    if not match:
        return ""
    bean = match.group(1)
    if bean in SKIP_BEANS:
        return ""
    return bean


def _extract_process_body(
    result: Extraction,
    ctx: FileContext,
    process: ET.Element,
    process_id: str,
    messages: dict[str, tuple[str, str, int]],
    signals: dict[str, tuple[str, str, int]],
    delegates: list[dict[str, str]],
) -> None:
    process_node_id = bpmn_process_id(process_id)
    for element in process.iter():
        tag = _local(element.tag)
        line = _line_of(ctx.source, element.attrib.get("id") or tag)

        if tag in DELEGATE_TAGS or tag in {"serviceTask", "sendTask", "scriptTask"}:
            _collect_delegates(element, delegates)
            topic = _topic_of(element)
            if topic:
                publish_task(
                    result,
                    process_id,
                    topic,
                    line=line,
                    extra={"task_id": element.attrib.get("id") or ""},
                )

        if tag == "callActivity":
            called = (element.attrib.get("calledElement") or "").strip()
            if not called:
                called = _nested_attr(element, "calledElement", "processId")
            if called:
                link_process_call(
                    result,
                    process_id,
                    called,
                    line=line,
                    extra={"call_activity": element.attrib.get("id") or ""},
                )

        if tag == "businessRuleTask":
            decision = _decision_ref(element)
            if decision:
                evaluate_decision(
                    result,
                    [process_node_id],
                    decision,
                    line=line,
                    extra={"business_rule_task": element.attrib.get("id") or ""},
                )

        if tag in SEND_EVENT_TAGS or tag in RECEIVE_EVENT_TAGS or tag.endswith("Event"):
            message_name = _event_message_name(element, messages, signals)
            if message_name:
                if tag in SEND_EVENT_TAGS or _is_throw_event(tag, element):
                    send_message(
                        result,
                        [process_node_id],
                        message_name,
                        line=line,
                        extra={"event": tag},
                    )
                if tag in RECEIVE_EVENT_TAGS or _is_catch_event(tag, element):
                    receive_message(
                        result,
                        [process_node_id],
                        message_name,
                        line=line,
                        extra={"event": tag},
                    )

        if tag == "taskDefinition":
            topic = (element.attrib.get("type") or _attr(element, "type")).strip()
            if topic:
                publish_task(result, process_id, topic, line=line, extra={"zeebe": True})

        if tag == "calledElement":
            called = (element.attrib.get("processId") or _attr(element, "processId")).strip()
            if called:
                link_process_call(result, process_id, called, line=line, extra={"zeebe": True})

        if tag == "calledDecision":
            decision = (element.attrib.get("decisionId") or _attr(element, "decisionId")).strip()
            if decision:
                evaluate_decision(
                    result,
                    [process_node_id],
                    decision,
                    line=line,
                    extra={"zeebe": True},
                )

        if tag == "subscription":
            # Message correlation is already modeled via messageEventDefinition.
            continue


def _collect_delegates(element: ET.Element, delegates: list[dict[str, str]]) -> None:
    class_name = _attr(element, *CLASS_ATTRS)
    if class_name:
        delegates.append({"ref": class_name, "kind": "class"})
    expression = _attr(element, *DELEGATE_ATTRS) or _attr(element, *EXPRESSION_ATTRS)
    bean = parse_expression_bean(expression)
    if bean:
        delegates.append({"ref": bean, "kind": "bean", "expression": expression})
    for child in element.iter():
        child_tag = _local(child.tag)
        if child_tag in {"executionListener", "taskListener"} and child is not element:
            _collect_delegates(child, delegates)
        class_name = _attr(child, *CLASS_ATTRS)
        if class_name and child is not element:
            delegates.append({"ref": class_name, "kind": "class"})
        expression = _attr(child, *DELEGATE_ATTRS) or (
            _attr(child, *EXPRESSION_ATTRS) if child_tag in DELEGATE_TAGS else ""
        )
        bean = parse_expression_bean(expression)
        if bean:
            delegates.append({"ref": bean, "kind": "bean", "expression": expression})


def _topic_of(element: ET.Element) -> str:
    topic = _attr(element, *TOPIC_ATTRS)
    if topic:
        return topic
    for child in element.iter():
        if _local(child.tag) == "taskDefinition":
            topic = (child.attrib.get("type") or _attr(child, "type")).strip()
            if topic:
                return topic
        topic = _attr(child, *TOPIC_ATTRS)
        if topic:
            return topic
    return ""


def _decision_ref(element: ET.Element) -> str:
    decision = _attr(element, *DECISION_ATTRS)
    if decision:
        return decision
    for child in element.iter():
        tag = _local(child.tag)
        if tag == "calledDecision":
            decision = (child.attrib.get("decisionId") or _attr(child, "decisionId")).strip()
            if decision:
                return decision
        decision = _attr(child, *DECISION_ATTRS)
        if decision:
            return decision
        if tag == "field" and (_attr(child, "name") == "decisionTableReferenceKey"):
            text = _field_string(child)
            if text:
                return text
    return ""


def _field_string(field: ET.Element) -> str:
    if field.attrib.get("stringValue"):
        return field.attrib["stringValue"].strip()
    string_attr = _attr(field, "stringValue", "expression")
    if string_attr and not string_attr.startswith("${"):
        return string_attr.strip()
    for child in field:
        if _local(child.tag) in {"string", "expression"}:
            text = (child.text or "").strip()
            if text:
                return text
    return (field.text or "").strip()


def _event_message_name(
    element: ET.Element,
    messages: dict[str, tuple[str, str, int]],
    signals: dict[str, tuple[str, str, int]],
) -> str:
    message_ref = (element.attrib.get("messageRef") or _attr(element, "messageRef")).strip()
    signal_ref = (element.attrib.get("signalRef") or _attr(element, "signalRef")).strip()
    for child in element.iter():
        tag = _local(child.tag)
        if tag == "messageEventDefinition":
            message_ref = message_ref or (
                child.attrib.get("messageRef") or _attr(child, "messageRef")
            ).strip()
        elif tag == "signalEventDefinition":
            signal_ref = signal_ref or (
                child.attrib.get("signalRef") or _attr(child, "signalRef")
            ).strip()
    if message_ref:
        if message_ref in messages:
            return messages[message_ref][1]
        return message_ref
    if signal_ref:
        if signal_ref in signals:
            return signals[signal_ref][1]
        return signal_ref
    return ""


def _is_throw_event(tag: str, element: ET.Element) -> bool:
    if tag in SEND_EVENT_TAGS:
        return True
    return tag == "intermediateThrowEvent" or (
        tag.endswith("Event") and any(_local(child.tag) == "messageEventDefinition" for child in element)
        and "Throw" in tag
    )


def _is_catch_event(tag: str, element: ET.Element) -> bool:
    if tag in RECEIVE_EVENT_TAGS:
        return True
    return "Catch" in tag or tag in {"startEvent", "boundaryEvent"}


def _collect_named(root: ET.Element, tag_name: str) -> dict[str, tuple[str, str, int]]:
    found: dict[str, tuple[str, str, int]] = {}
    source_hint = ET.tostring(root, encoding="unicode")
    for element in root.iter():
        if _local(element.tag) != tag_name:
            continue
        item_id = (element.attrib.get("id") or "").strip()
        name = (element.attrib.get("name") or item_id).strip()
        if not item_id and not name:
            continue
        key = item_id or name
        found[key] = (item_id or name, name or item_id, _line_of(source_hint, key))
    return found


def _nested_attr(element: ET.Element, child_tag: str, attr_name: str) -> str:
    for child in element.iter():
        if _local(child.tag) == child_tag:
            value = (child.attrib.get(attr_name) or _attr(child, attr_name)).strip()
            if value:
                return value
    return ""


def _attr(element: ET.Element, *names: str) -> str:
    wanted = set(names)
    for key, value in element.attrib.items():
        if _local(key) in wanted and value and str(value).strip():
            return str(value).strip()
    return ""


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _parse_xml(source: str) -> ET.Element | None:
    try:
        return parse_xml(source)
    except XML_PARSE_ERRORS:
        return None


def _looks_like_bpmn(root: ET.Element, ctx: FileContext) -> bool:
    name = ctx.path.name.lower()
    if name.endswith((".bpmn", ".bpmn20.xml", ".bpmn2")):
        return True
    local = _local(root.tag).lower()
    if local != "definitions":
        return any(_local(element.tag) == "process" for element in root.iter())
    blob = " ".join(_local(element.tag) for element in list(root)[:20]).lower()
    return "process" in blob or "message" in blob or "bpmn" in ctx.source[:800].lower()


def _looks_like_dmn(root: ET.Element, ctx: FileContext) -> bool:
    name = ctx.path.name.lower()
    if name.endswith((".dmn", ".dmn11.xml")):
        return True
    return any(_local(element.tag) == "decision" for element in root.iter()) and (
        "dmn" in ctx.source[:800].lower() or "decision" in _local(root.tag).lower()
    )


def _engine_hint(source: str) -> str:
    head = source[:2000].lower()
    if "zeebe" in head or "camunda.org/schema/zeebe" in head:
        return "camunda8"
    if "flowable" in head:
        return "flowable"
    if "activiti" in head:
        return "activiti"
    if "camunda" in head:
        return "camunda7"
    return "bpmn"


def _line_of(source: str, needle: str) -> int:
    if not needle:
        return 1
    for index, line in enumerate(source.splitlines(), start=1):
        if needle in line:
            return index
    return 1


def _unique_delegates(items: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, str]] = []
    for item in items:
        key = (item.get("kind") or "", item.get("ref") or "")
        if not key[1] or key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique
