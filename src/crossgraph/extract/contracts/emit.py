"""Shared helpers for emitting SOAP and schema contract nodes."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.ids import (
    avro_schema_key,
    file_id,
    jsonschema_key,
    schema_type_id,
    soap_operation_id,
    soap_operation_key,
    xsd_schema_key,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def owner_id(ctx: FileContext) -> str:
    return file_id(ctx.repo, ctx.relative_path)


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


def add_soap_operation(
    result: Extraction,
    *,
    service: str | None = None,
    operation: str | None = None,
    namespace: str | None = None,
    local_part: str | None = None,
    extra: dict | None = None,
) -> Node | None:
    key = soap_operation_key(
        service=service,
        operation=operation,
        namespace=namespace,
        local_part=local_part,
    )
    if not key:
        return None
    payload = {
        "service": (service or "").strip(),
        "operation": (operation or local_part or "").strip(),
        "namespace": (namespace or "").strip(),
        "local_part": (local_part or operation or "").strip(),
        **(extra or {}),
    }
    aliases = list(payload.get("aliases") or [])
    qname = soap_operation_key(namespace=namespace, local_part=local_part or operation)
    if qname and qname != key and qname not in aliases:
        aliases.append(qname)
    if operation and operation not in aliases and operation != key:
        aliases.append(operation)
    payload["aliases"] = aliases
    node = Node(
        id=soap_operation_id(key=key),
        kind=NodeKind.SOAP_OPERATION,
        name=key,
        qualified_name=key,
        extra=payload,
    )
    result.nodes.append(node)
    return node


def define_soap_operation(
    result: Extraction,
    ctx: FileContext,
    *,
    service: str | None = None,
    operation: str | None = None,
    namespace: str | None = None,
    local_part: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> Node | None:
    node = add_soap_operation(
        result,
        service=service,
        operation=operation,
        namespace=namespace,
        local_part=local_part,
        extra=extra,
    )
    if node is None:
        return None
    add_edge(result, owner_id(ctx), node.id, EdgeKind.SOAP_DEFINES, line=line, extra=extra)
    return node


def implement_soap_operation(
    result: Extraction,
    ctx: FileContext,
    *,
    service: str | None = None,
    operation: str | None = None,
    namespace: str | None = None,
    local_part: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> Node | None:
    node = add_soap_operation(
        result,
        service=service,
        operation=operation,
        namespace=namespace,
        local_part=local_part,
        extra=extra,
    )
    if node is None:
        return None
    add_edge(result, owner_id(ctx), node.id, EdgeKind.SOAP_IMPLEMENTS, line=line, extra=extra)
    return node


def call_soap_operation(
    result: Extraction,
    ctx: FileContext,
    *,
    service: str | None = None,
    operation: str | None = None,
    namespace: str | None = None,
    local_part: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> Node | None:
    node = add_soap_operation(
        result,
        service=service,
        operation=operation,
        namespace=namespace,
        local_part=local_part,
        extra=extra,
    )
    if node is None:
        return None
    add_edge(result, owner_id(ctx), node.id, EdgeKind.SOAP_CALLS, line=line, extra=extra)
    return node


def add_schema_type(
    result: Extraction,
    key: str,
    *,
    name: str | None = None,
    extra: dict | None = None,
) -> Node | None:
    key = key.strip()
    if not key:
        return None
    display = (name or key.split(":")[-1].split(".")[-1] or key).strip()
    node = Node(
        id=schema_type_id(key),
        kind=NodeKind.SCHEMA_TYPE,
        name=display,
        qualified_name=key,
        extra={"schema_key": key, **(extra or {})},
    )
    result.nodes.append(node)
    return node


def define_schema_type(
    result: Extraction,
    ctx: FileContext,
    key: str,
    *,
    name: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> Node | None:
    node = add_schema_type(result, key, name=name, extra=extra)
    if node is None:
        return None
    add_edge(result, owner_id(ctx), node.id, EdgeKind.SCHEMA_DEFINES, line=line, extra=extra)
    return node


def use_schema_type(
    result: Extraction,
    ctx: FileContext,
    key: str,
    *,
    name: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
    owner: str | None = None,
) -> Node | None:
    node = add_schema_type(result, key, name=name, extra=extra)
    if node is None:
        return None
    add_edge(result, owner or owner_id(ctx), node.id, EdgeKind.SCHEMA_USES, line=line, extra=extra)
    return node


def xsd_key(namespace: str, type_name: str) -> str:
    return xsd_schema_key(namespace, type_name)


def avro_key(namespace: str, name: str) -> str:
    return avro_schema_key(namespace, name)


def json_key(id_or_title: str) -> str:
    return jsonschema_key(id_or_title)
