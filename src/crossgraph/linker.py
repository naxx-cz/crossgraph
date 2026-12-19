"""Deterministic cross-repo linker for HTTP, SQL, messaging, gRPC, GraphQL, and OpenAPI."""

from __future__ import annotations

from collections import defaultdict

from crossgraph.http_paths import methods_match, paths_match
from crossgraph.ids import rabbitmq_queue_id
from crossgraph.models import Edge, EdgeKind, Graph, Node, NodeKind, SymbolKind


def link_graph(graph: Graph) -> Graph:
    _resolve_inherits(graph)
    _link_http(graph)
    _link_openapi(graph)
    _link_rabbitmq(graph)
    _link_grpc(graph)
    return graph


def _resolve_inherits(graph: Graph) -> None:
    symbols_by_name: dict[str, list[Node]] = defaultdict(list)
    for node in graph.nodes.values():
        if node.kind == NodeKind.SYMBOL and node.symbol_kind in {
            SymbolKind.CLASS,
            SymbolKind.INTERFACE,
        }:
            symbols_by_name[node.name].append(node)
    for node in list(graph.nodes.values()):
        if node.kind != NodeKind.SYMBOL:
            continue
        for base in node.extra.get("bases") or []:
            simple = str(base).split(".")[-1]
            for target in symbols_by_name.get(simple, []):
                if target.id == node.id:
                    continue
                graph.add_edge(Edge(src=node.id, dst=target.id, kind=EdgeKind.INHERITS))


def _link_http(graph: Graph) -> None:
    endpoints = [node for node in graph.nodes.values() if node.kind == NodeKind.HTTP_ENDPOINT]
    calls = [node for node in graph.nodes.values() if node.kind == NodeKind.HTTP_CLIENT_CALL]
    for call in calls:
        call_method = str(call.extra.get("method") or "GET")
        call_path = str(call.extra.get("path") or call.name)
        for endpoint in endpoints:
            if (
                call.repo
                and endpoint.repo
                and call.repo == endpoint.repo
                and call.path == endpoint.path
            ):
                # Skip linking a controller mapping to extracted client noise in the same file.
                continue
            endpoint_method = str(endpoint.extra.get("method") or "GET")
            endpoint_path = str(endpoint.extra.get("path") or "")
            if methods_match(call_method, endpoint_method) and paths_match(call_path, endpoint_path):
                extra = {
                    "client_repo": call.repo,
                    "server_repo": endpoint.repo,
                    "path": endpoint_path,
                }
                graph.add_edge(
                    Edge(
                        src=call.id,
                        dst=endpoint.id,
                        kind=EdgeKind.HTTP_CALLS,
                        extra=extra,
                    )
                )
                for caller_id in _caller_ids(call):
                    if caller_id in graph.nodes:
                        graph.add_edge(
                            Edge(
                                src=caller_id,
                                dst=endpoint.id,
                                kind=EdgeKind.HTTP_CALLS,
                                extra={**extra, "caller": True},
                            )
                        )


def _caller_ids(call: Node) -> list[str]:
    ids: list[str] = []
    primary = call.extra.get("caller_id")
    if isinstance(primary, str) and primary:
        ids.append(primary)
    extra_ids = call.extra.get("caller_ids") or []
    if isinstance(extra_ids, list):
        ids.extend(str(item) for item in extra_ids if item)
    seen: set[str] = set()
    unique: list[str] = []
    for item in ids:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _link_openapi(graph: Graph) -> None:
    endpoints = [node for node in graph.nodes.values() if node.kind == NodeKind.HTTP_ENDPOINT]
    contracts = [node for node in endpoints if node.extra.get("contract")]
    servers = [node for node in endpoints if not node.extra.get("contract")]
    for contract in contracts:
        contract_method = str(contract.extra.get("method") or "GET")
        contract_path = str(contract.extra.get("path") or "")
        for server in servers:
            if contract.repo and server.repo and contract.repo == server.repo:
                continue
            server_method = str(server.extra.get("method") or "GET")
            server_path = str(server.extra.get("path") or "")
            if methods_match(contract_method, server_method) and paths_match(contract_path, server_path):
                graph.add_edge(
                    Edge(
                        src=server.id,
                        dst=contract.id,
                        kind=EdgeKind.OPENAPI_DEFINES,
                        extra={
                            "server_repo": server.repo,
                            "contract_repo": contract.repo,
                            "path": contract_path,
                            "linked": True,
                        },
                    )
                )


def _link_rabbitmq(graph: Graph) -> None:
    queues = {
        node.name: node
        for node in graph.nodes.values()
        if node.kind == NodeKind.RABBITMQ_QUEUE
    }
    # If a publisher used exchange + routing key, also attach it to a queue whose
    # binding or name matches that routing key so producers and consumers meet.
    publish_edges = [
        edge for edge in graph.edges.values() if edge.kind == EdgeKind.RABBITMQ_PUBLISHES
    ]
    consume_queues = {
        graph.nodes[edge.dst].name
        for edge in graph.edges.values()
        if edge.kind == EdgeKind.RABBITMQ_CONSUMES and edge.dst in graph.nodes
    }
    for edge in publish_edges:
        routing = str(edge.extra.get("routing_key") or "")
        if not routing:
            continue
        candidates = []
        if routing in queues:
            candidates.append(queues[routing])
        for queue_name, queue_node in queues.items():
            if queue_node.extra.get("routing_key") == routing or queue_name.endswith(routing):
                candidates.append(queue_node)
        if not candidates:
            for queue_name in consume_queues:
                if routing in queue_name or queue_name in routing:
                    node = queues.get(queue_name) or Node(
                        id=rabbitmq_queue_id(queue_name),
                        kind=NodeKind.RABBITMQ_QUEUE,
                        name=queue_name,
                        qualified_name=queue_name,
                    )
                    graph.add_node(node)
                    candidates.append(node)
        for queue_node in candidates:
            graph.add_edge(
                Edge(
                    src=edge.src,
                    dst=queue_node.id,
                    kind=EdgeKind.RABBITMQ_PUBLISHES,
                    extra={"routing_key": routing, "linked": True},
                )
            )


def _link_grpc(graph: Graph) -> None:
    _alias_grpc_kind(graph, NodeKind.GRPC_METHOD, "service_method")
    _alias_grpc_kind(graph, NodeKind.GRPC_SERVICE, "service")


def _alias_grpc_kind(graph: Graph, kind: NodeKind, group_key: str) -> None:
    groups: dict[str, list[Node]] = defaultdict(list)
    for node in graph.nodes.values():
        if node.kind != kind:
            continue
        key = str(node.extra.get(group_key) or node.name)
        groups[key].append(node)
    for group in groups.values():
        packaged = [node for node in group if node.extra.get("package")]
        unpackaged = [node for node in group if not node.extra.get("package")]
        if len(packaged) != 1 or not unpackaged:
            continue
        canonical = packaged[0]
        for node in unpackaged:
            _rewrite_node(graph, node, canonical)


def _rewrite_node(graph: Graph, old: Node, canonical: Node) -> None:
    if old.id == canonical.id:
        return
    graph.add_node(canonical)
    rewritten: list[Edge] = []
    for key, edge in list(graph.edges.items()):
        src = canonical.id if edge.src == old.id else edge.src
        dst = canonical.id if edge.dst == old.id else edge.dst
        if src == edge.src and dst == edge.dst:
            continue
        del graph.edges[key]
        rewritten.append(Edge(src=src, dst=dst, kind=edge.kind, extra={**edge.extra, "linked": True}))
    for edge in rewritten:
        graph.add_edge(edge)
    graph.nodes.pop(old.id, None)
