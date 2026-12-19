"""Shared helpers for emitting gRPC and GraphQL boundary nodes."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.rpc.textutil import line_of
from crossgraph.ids import (
    file_id,
    graphql_operation_id,
    grpc_method_id,
    grpc_method_key,
    grpc_service_id,
    grpc_service_key,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

OPERATION_TYPES = {
    "query": "Query",
    "mutation": "Mutation",
    "subscription": "Subscription",
    "Query": "Query",
    "Mutation": "Mutation",
    "Subscription": "Subscription",
}


def canonical_rpc_name(name: str) -> str:
    value = name.strip()
    if not value:
        return value
    if "_" in value:
        return "".join(part[:1].upper() + part[1:] for part in value.split("_") if part)
    if value[0].islower():
        return value[0].upper() + value[1:]
    return value


def canonical_service_name(name: str) -> str:
    value = name.strip().split(".")[-1]
    for suffix in ("Servicer", "Stub", "Client", "Grpc"):
        if value.endswith(suffix) and len(value) > len(suffix):
            value = value[: -len(suffix)]
            break
    if value.endswith("ServiceService"):
        value = value[: -len("Service")]
    return value


def owner_id(ctx: FileContext) -> str:
    return file_id(ctx.repo, ctx.relative_path)


def add_grpc_service(
    result: Extraction,
    service: str,
    *,
    package: str | None = None,
    extra: dict | None = None,
) -> Node:
    service = canonical_service_name(service)
    node = Node(
        id=grpc_service_id(service, package),
        kind=NodeKind.GRPC_SERVICE,
        name=service,
        qualified_name=grpc_service_key(service, package),
        extra={"service": service, "package": package or "", **(extra or {})},
    )
    result.nodes.append(node)
    return node


def add_grpc_method(
    result: Extraction,
    service: str,
    method: str,
    *,
    package: str | None = None,
    extra: dict | None = None,
) -> Node:
    service = canonical_service_name(service)
    method = canonical_rpc_name(method)
    add_grpc_service(result, service, package=package)
    node = Node(
        id=grpc_method_id(service, method, package),
        kind=NodeKind.GRPC_METHOD,
        name=f"{service}/{method}",
        qualified_name=grpc_method_key(service, method, package),
        extra={
            "service": service,
            "method": method,
            "package": package or "",
            "service_method": f"{service}/{method}",
            **(extra or {}),
        },
    )
    result.nodes.append(node)
    result.edges.append(
        Edge(
            src=grpc_service_id(service, package),
            dst=node.id,
            kind=EdgeKind.DEFINES,
        )
    )
    return node


def add_grpc_defines(
    result: Extraction,
    ctx: FileContext,
    service: str,
    method: str | None = None,
    *,
    package: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    owner = owner_id(ctx)
    if method is None:
        node = add_grpc_service(result, service, package=package, extra=extra)
    else:
        node = add_grpc_method(result, service, method, package=package, extra=extra)
    payload = {"line": line} if line is not None else {}
    result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.GRPC_DEFINES, extra=payload))


def add_grpc_implements(
    result: Extraction,
    ctx: FileContext,
    service: str,
    method: str,
    *,
    package: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    node = add_grpc_method(result, service, method, package=package, extra=extra)
    payload = {"line": line} if line is not None else {}
    if extra:
        payload.update({key: extra[key] for key in extra if key in {"framework", "language"}})
    result.edges.append(
        Edge(src=owner_id(ctx), dst=node.id, kind=EdgeKind.GRPC_IMPLEMENTS, extra=payload)
    )


def add_grpc_calls(
    result: Extraction,
    ctx: FileContext,
    service: str,
    method: str,
    *,
    package: str | None = None,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    node = add_grpc_method(result, service, method, package=package, extra=extra)
    payload = {"line": line} if line is not None else {}
    if extra:
        payload.update({key: extra[key] for key in extra if key in {"framework", "language"}})
    result.edges.append(Edge(src=owner_id(ctx), dst=node.id, kind=EdgeKind.GRPC_CALLS, extra=payload))


def normalize_operation_type(value: str) -> str:
    return OPERATION_TYPES.get(value, OPERATION_TYPES.get(value.lower(), "Query"))


def add_graphql_operation(
    result: Extraction,
    operation_type: str,
    field_name: str,
    extra: dict | None = None,
) -> Node:
    kind = normalize_operation_type(operation_type)
    field = field_name.strip()
    node = Node(
        id=graphql_operation_id(kind, field),
        kind=NodeKind.GRAPHQL_OPERATION,
        name=f"{kind}.{field}",
        qualified_name=f"{kind}.{field}",
        extra={"operation_type": kind, "field": field, **(extra or {})},
    )
    result.nodes.append(node)
    return node


def add_graphql_edge(
    result: Extraction,
    ctx: FileContext,
    operation_type: str,
    field_name: str,
    edge_kind: EdgeKind,
    *,
    line: int | None = None,
    extra: dict | None = None,
) -> None:
    node = add_graphql_operation(result, operation_type, field_name, extra=extra)
    payload = {"line": line} if line is not None else {}
    result.edges.append(Edge(src=owner_id(ctx), dst=node.id, kind=edge_kind, extra=payload))


__all__ = [
    "add_graphql_edge",
    "add_graphql_operation",
    "add_grpc_calls",
    "add_grpc_defines",
    "add_grpc_implements",
    "add_grpc_method",
    "add_grpc_service",
    "canonical_rpc_name",
    "canonical_service_name",
    "line_of",
    "normalize_operation_type",
    "owner_id",
]
