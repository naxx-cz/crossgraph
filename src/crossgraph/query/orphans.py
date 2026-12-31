"""Detect asymmetric or dangling cross-repo boundaries."""

from __future__ import annotations

from typing import Any

from crossgraph.models import Edge, EdgeKind, Node, NodeKind
from crossgraph.query.common import (
    BOUNDARY_NODE_KINDS,
    compact_node,
    expand_kind_filters,
    incident_locations,
    node_repos,
)
from crossgraph.store import GraphStore

PRODUCE_EDGES = {
    EdgeKind.KAFKA_PRODUCES,
    EdgeKind.JMS_SENDS,
    EdgeKind.RABBITMQ_PUBLISHES,
    EdgeKind.NATS_PUBLISHES,
    EdgeKind.SQS_SENDS,
    EdgeKind.SNS_PUBLISHES,
    EdgeKind.REDIS_PUBLISHES,
}
CONSUME_EDGES = {
    EdgeKind.KAFKA_CONSUMES,
    EdgeKind.JMS_CONSUMES,
    EdgeKind.RABBITMQ_CONSUMES,
    EdgeKind.NATS_CONSUMES,
    EdgeKind.SQS_CONSUMES,
    EdgeKind.REDIS_SUBSCRIBES,
}
TOPIC_KINDS = {
    NodeKind.KAFKA_TOPIC,
    NodeKind.JMS_DESTINATION,
    NodeKind.RABBITMQ_QUEUE,
    NodeKind.RABBITMQ_EXCHANGE,
    NodeKind.NATS_SUBJECT,
    NodeKind.SQS_QUEUE,
    NodeKind.SNS_TOPIC,
}
WRITE_EDGES = {
    EdgeKind.SQL_WRITES,
    EdgeKind.SQL_DEFINES,
    EdgeKind.REDIS_WRITES,
    EdgeKind.MONGO_WRITES,
    EdgeKind.ELASTICSEARCH_WRITES,
    EdgeKind.S3_WRITES,
}
READ_EDGES = {
    EdgeKind.SQL_READS,
    EdgeKind.REDIS_READS,
    EdgeKind.MONGO_READS,
    EdgeKind.ELASTICSEARCH_READS,
    EdgeKind.S3_READS,
}
DATASTORE_KINDS = {
    NodeKind.DB_TABLE,
    NodeKind.REDIS_KEY,
    NodeKind.MONGO_COLLECTION,
    NodeKind.ELASTICSEARCH_INDEX,
    NodeKind.S3_BUCKET,
}
SERVER_EDGES = {
    EdgeKind.GRPC_IMPLEMENTS,
    EdgeKind.GRPC_DEFINES,
    EdgeKind.GRAPHQL_RESOLVES,
    EdgeKind.GRAPHQL_DEFINES,
    EdgeKind.SOAP_IMPLEMENTS,
    EdgeKind.SOAP_DEFINES,
    EdgeKind.OPENAPI_DEFINES,
}
CLIENT_EDGES = {
    EdgeKind.HTTP_CALLS,
    EdgeKind.GRPC_CALLS,
    EdgeKind.GRAPHQL_CALLS,
    EdgeKind.SOAP_CALLS,
}


def find_orphan_boundaries(
    store: GraphStore,
    *,
    repo: str | None = None,
    kinds: list[str] | None = None,
) -> dict[str, Any]:
    kind_filter = expand_kind_filters(kinds)
    buckets: dict[str, list[dict[str, Any]]] = {
        "unconsumed_producers": [],
        "missing_producers": [],
        "uncalled_endpoints": [],
        "unresolved_clients": [],
        "unused_tables_or_datastores": [],
        "unimplemented_workflow_tasks": [],
        "unused_schemas": [],
    }

    nodes: list[Node] = []
    for kind in BOUNDARY_NODE_KINDS:
        if kind_filter is not None and kind not in kind_filter:
            continue
        nodes.extend(store.list_nodes(kind=kind))

    for node in nodes:
        outgoing, incoming = store.neighbors(node.id)
        edges = [*outgoing, *incoming]
        if repo and not _touches_repo(store, node, edges, repo):
            continue
        _classify(store, node, edges, buckets)

    counts = {key: len(value) for key, value in buckets.items()}
    total = sum(counts.values())
    return {
        "repo": repo,
        "kinds": kinds,
        "counts": counts,
        "total": total,
        **buckets,
        "summary": _summary(repo, counts, total),
    }


def _classify(
    store: GraphStore,
    node: Node,
    edges: list[Edge],
    buckets: dict[str, list[dict[str, Any]]],
) -> None:
    kinds = {edge.kind for edge in edges}
    if node.kind in TOPIC_KINDS or (
        node.kind == NodeKind.REDIS_KEY
        and (kinds & {EdgeKind.REDIS_PUBLISHES, EdgeKind.REDIS_SUBSCRIBES})
    ):
        produces = bool(kinds & PRODUCE_EDGES)
        consumes = bool(kinds & CONSUME_EDGES)
        if node.kind == NodeKind.RABBITMQ_EXCHANGE and produces and not consumes:
            consumes = _exchange_consumed_via_binding(store, node)
        if produces and not consumes:
            buckets["unconsumed_producers"].append(
                _orphan(store, node, "produced but never consumed")
            )
        elif consumes and not produces:
            buckets["missing_producers"].append(_orphan(store, node, "consumed but never produced"))
        return

    if node.kind == NodeKind.HTTP_CLIENT_CALL:
        linked = EdgeKind.HTTP_CALLS in {edge.kind for edge in store.list_edges(src=node.id)}
        if not linked and not _http_client_has_matching_endpoint(store, node):
            buckets["unresolved_clients"].append(
                _orphan(store, node, "HTTP client has no matching server handler")
            )
        return

    if node.kind == NodeKind.HTTP_ENDPOINT:
        callers = [edge for edge in edges if edge.kind == EdgeKind.HTTP_CALLS]
        defined = [edge for edge in edges if edge.kind == EdgeKind.OPENAPI_DEFINES]
        if not callers and not _http_endpoint_has_matching_client(store, node):
            buckets["uncalled_endpoints"].append(
                _orphan(store, node, "HTTP endpoint has zero known callers")
            )
        if defined and not callers:
            buckets["unused_schemas"].append(
                _orphan(store, node, "OpenAPI contract has zero consumers")
            )
        return

    if node.kind in {NodeKind.GRPC_METHOD, NodeKind.GRAPHQL_OPERATION, NodeKind.SOAP_OPERATION}:
        callers = [edge for edge in edges if edge.kind in CLIENT_EDGES]
        servers = [edge for edge in edges if edge.kind in SERVER_EDGES]
        if callers and not servers:
            buckets["unresolved_clients"].append(
                _orphan(store, node, f"{node.kind} is called but has no matching server/handler")
            )
        if servers and not callers:
            buckets["uncalled_endpoints"].append(
                _orphan(store, node, f"{node.kind} is exposed with zero known callers")
            )
        if node.kind == NodeKind.GRPC_METHOD and EdgeKind.GRPC_DEFINES in kinds and not callers:
            buckets["unused_schemas"].append(
                _orphan(store, node, "Protobuf RPC has zero consumers")
            )
        return

    if node.kind in DATASTORE_KINDS:
        writes = bool(kinds & WRITE_EDGES) or (
            node.kind == NodeKind.REDIS_KEY and EdgeKind.REDIS_PUBLISHES in kinds
        )
        reads = bool(kinds & READ_EDGES) or (
            node.kind == NodeKind.REDIS_KEY and EdgeKind.REDIS_SUBSCRIBES in kinds
        )
        if not writes and not reads:
            buckets["unused_tables_or_datastores"].append(
                _orphan(store, node, "datastore has no readers or writers")
            )
        elif writes and not reads:
            buckets["unused_tables_or_datastores"].append(
                _orphan(store, node, "write-only datastore boundary")
            )
        elif reads and not writes:
            buckets["unused_tables_or_datastores"].append(
                _orphan(store, node, "read-only datastore boundary")
            )
        return

    if node.kind == NodeKind.BPMN_TASK_TOPIC:
        published = EdgeKind.BPMN_PUBLISHES_TASK in kinds
        handled = EdgeKind.BPMN_HANDLES_TASK in kinds
        if published and not handled:
            buckets["unimplemented_workflow_tasks"].append(
                _orphan(store, node, "BPMN service task has no implementing worker")
            )
        elif handled and not published:
            buckets["unimplemented_workflow_tasks"].append(
                _orphan(store, node, "BPMN worker has no publishing process")
            )
        return

    if node.kind == NodeKind.BPMN_PROCESS:
        pending = node.extra.get("pending_delegates") or []
        delegates = [edge for edge in edges if edge.kind == EdgeKind.BPMN_DELEGATES_TO]
        linked_refs = {str(edge.extra.get("delegate") or "") for edge in delegates}
        for item in pending:
            if not isinstance(item, dict):
                continue
            ref = str(item.get("ref") or "")
            if (
                ref
                and ref not in linked_refs
                and not _delegate_linked(ref, linked_refs, delegates, store)
            ):
                buckets["unimplemented_workflow_tasks"].append(
                    _orphan(store, node, f"BPMN delegate {ref} has no implementing class")
                )
        starters = [edge for edge in edges if edge.kind == EdgeKind.BPMN_STARTS_PROCESS]
        callers = [edge for edge in edges if edge.kind == EdgeKind.BPMN_CALLS_PROCESS]
        if not starters and not callers and EdgeKind.BPMN_DEFINES in kinds:
            buckets["unimplemented_workflow_tasks"].append(
                _orphan(store, node, "BPMN process has no known starter or caller")
            )
        return

    if node.kind == NodeKind.BPMN_MESSAGE:
        sends = EdgeKind.BPMN_SENDS_MESSAGE in kinds
        receives = EdgeKind.BPMN_RECEIVES_MESSAGE in kinds
        if sends and not receives:
            buckets["unimplemented_workflow_tasks"].append(
                _orphan(store, node, "BPMN message is sent but never received")
            )
        elif receives and not sends:
            buckets["unimplemented_workflow_tasks"].append(
                _orphan(store, node, "BPMN message is received but never sent")
            )
        return

    if node.kind == NodeKind.DMN_DECISION:
        if EdgeKind.DMN_DEFINES in kinds and EdgeKind.DMN_EVALUATES not in kinds:
            buckets["unimplemented_workflow_tasks"].append(
                _orphan(store, node, "DMN decision has no evaluating caller")
            )
        elif EdgeKind.DMN_EVALUATES in kinds and EdgeKind.DMN_DEFINES not in kinds:
            buckets["unimplemented_workflow_tasks"].append(
                _orphan(store, node, "DMN evaluation has no defining decision table")
            )
        return

    if node.kind == NodeKind.SCHEMA_TYPE:
        defined = EdgeKind.SCHEMA_DEFINES in kinds
        used = EdgeKind.SCHEMA_USES in kinds
        if defined and not used:
            buckets["unused_schemas"].append(
                _orphan(store, node, "schema contract has zero consumers")
            )
        return


def _exchange_consumed_via_binding(store: GraphStore, exchange: Node) -> bool:
    for queue in store.list_nodes(kind=NodeKind.RABBITMQ_QUEUE):
        bound = str(queue.extra.get("exchange") or "")
        if bound != exchange.name:
            continue
        outgoing, incoming = store.neighbors(queue.id)
        if any(edge.kind == EdgeKind.RABBITMQ_CONSUMES for edge in (*outgoing, *incoming)):
            return True
    return False


def _http_client_has_matching_endpoint(store: GraphStore, client: Node) -> bool:
    from crossgraph.http_paths import methods_match, path_match_kind

    client_method = str(client.extra.get("method") or "GET")
    client_path = str(client.extra.get("path") or client.name)
    for endpoint in store.list_nodes(kind=NodeKind.HTTP_ENDPOINT):
        if (
            client.repo
            and endpoint.repo
            and client.repo == endpoint.repo
            and client.path == endpoint.path
        ):
            continue
        endpoint_method = str(endpoint.extra.get("method") or "GET")
        endpoint_path = str(endpoint.extra.get("path") or "")
        if methods_match(client_method, endpoint_method) and path_match_kind(
            client_path, endpoint_path
        ):
            return True
    return False


def _http_endpoint_has_matching_client(store: GraphStore, endpoint: Node) -> bool:
    from crossgraph.http_paths import methods_match, path_match_kind

    endpoint_method = str(endpoint.extra.get("method") or "GET")
    endpoint_path = str(endpoint.extra.get("path") or "")
    for client in store.list_nodes(kind=NodeKind.HTTP_CLIENT_CALL):
        if (
            client.repo
            and endpoint.repo
            and client.repo == endpoint.repo
            and client.path == endpoint.path
        ):
            continue
        client_method = str(client.extra.get("method") or "GET")
        client_path = str(client.extra.get("path") or client.name)
        if methods_match(client_method, endpoint_method) and path_match_kind(
            client_path, endpoint_path
        ):
            return True
    return False


def _delegate_linked(
    ref: str, linked_refs: set[str], delegates: list[Edge], store: GraphStore
) -> bool:
    simple = ref.split(".")[-1]
    camel = simple[:1].lower() + simple[1:] if simple else ""
    candidates = {ref, simple, camel, simple[:1].upper() + simple[1:] if simple else ""}
    if candidates & linked_refs:
        return True
    for edge in delegates:
        target = store.get_node(edge.dst)
        if target and target.name in candidates:
            return True
    return False


def _touches_repo(store: GraphStore, node: Node, edges: list[Edge], repo: str) -> bool:
    if repo in node_repos(node):
        return True
    for edge in edges:
        other_id = edge.dst if edge.src == node.id else edge.src
        other = store.get_node(other_id)
        if other and repo in node_repos(other):
            return True
    return False


def _orphan(store: GraphStore, node: Node, reason: str) -> dict[str, Any]:
    locations = incident_locations(store, node)
    primary = locations[0] if locations else {}
    return {
        **compact_node(node),
        "reason": reason,
        "repo": node.repo or primary.get("repo"),
        "file": node.path or primary.get("file"),
        "line": node.start_line or primary.get("line"),
        "locations": locations,
    }


def _summary(repo: str | None, counts: dict[str, int], total: int) -> str:
    scope = f" in {repo}" if repo else ""
    if total == 0:
        return f"No orphan or dangling boundaries found{scope}."
    parts = [f"{count} {name.replace('_', ' ')}" for name, count in counts.items() if count]
    return f"Found {total} orphan boundary issue(s){scope}: " + ", ".join(parts) + "."
