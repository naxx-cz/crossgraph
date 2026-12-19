from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.extract.rpc.extract import extract_rpc
from crossgraph.extract.rpc.graphql import extract_graphql_code
from crossgraph.extract.rpc.graphql_schema import extract_graphql_schema
from crossgraph.extract.rpc.grpc import extract_grpc_code
from crossgraph.extract.rpc.proto import extract_proto
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "rpc-deep"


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


def _methods(extraction, kind: EdgeKind) -> set[str]:
    ids = {edge.dst for edge in extraction.edges if edge.kind == kind}
    return {node.name for node in extraction.nodes if node.id in ids and node.kind == NodeKind.GRPC_METHOD}


def _ops(extraction, kind: EdgeKind) -> set[str]:
    ids = {edge.dst for edge in extraction.edges if edge.kind == kind}
    return {
        node.name for node in extraction.nodes if node.id in ids and node.kind == NodeKind.GRAPHQL_OPERATION
    }


def test_proto3_streaming_services_and_messages() -> None:
    extraction = extract_proto(_ctx("orders.proto"))
    assert any(node.kind == NodeKind.GRPC_SERVICE and node.name == "OrderService" for node in extraction.nodes)
    methods = {node.name: node for node in extraction.nodes if node.kind == NodeKind.GRPC_METHOD}
    assert "OrderService/GetOrder" in methods
    assert methods["OrderService/WatchOrders"].extra["server_streaming"] is True
    assert methods["OrderService/UploadOrders"].extra["client_streaming"] is True
    assert methods["OrderService/ChatOrders"].extra["client_streaming"] is True
    assert methods["OrderService/GetOrder"].extra["package"] == "orders.v1"
    assert "GetOrderRequest" in methods["OrderService/GetOrder"].extra["messages"]
    assert any(edge.kind == EdgeKind.GRPC_DEFINES for edge in extraction.edges)
    assert methods["OrderService/GetOrder"].qualified_name == "orders.v1.OrderService/GetOrder"


def test_proto2_service() -> None:
    extraction = extract_proto(_ctx("legacy.proto"))
    assert any(node.name == "PingService/Ping" for node in extraction.nodes)
    ping = next(node for node in extraction.nodes if node.name == "PingService/Ping")
    assert ping.extra["syntax"] == "proto2"
    assert ping.qualified_name == "legacy.v1.PingService/Ping"


def test_java_kotlin_grpc_server_and_client() -> None:
    server = extract_grpc_code(_ctx("OrderGrpcService.java"))
    assert "OrderService/GetOrder" in _methods(server, EdgeKind.GRPC_IMPLEMENTS)
    assert "OrderService/WatchOrders" in _methods(server, EdgeKind.GRPC_IMPLEMENTS)
    kotlin = extract_grpc_code(_ctx("OrderCoroutineService.kt"))
    assert "OrderService/GetOrder" in _methods(kotlin, EdgeKind.GRPC_IMPLEMENTS)
    client = extract_grpc_code(_ctx("OrderGrpcClient.java"))
    assert "OrderService/GetOrder" in _methods(client, EdgeKind.GRPC_CALLS)


def test_go_python_js_grpc_server_and_client() -> None:
    go_server = extract_grpc_code(_ctx("order_server.go"))
    go_client = extract_grpc_code(_ctx("order_client.go"))
    py_server = extract_grpc_code(_ctx("order_server.py"))
    py_client = extract_grpc_code(_ctx("order_client.py"))
    js_server = extract_grpc_code(_ctx("order_server.js"))
    ts_client = extract_grpc_code(_ctx("order_client.ts"))
    nest = extract_grpc_code(_ctx("order_nest.ts"))
    assert "OrderService/GetOrder" in _methods(go_server, EdgeKind.GRPC_IMPLEMENTS)
    assert "OrderService/GetOrder" in _methods(go_client, EdgeKind.GRPC_CALLS)
    assert "OrderService/GetOrder" in _methods(py_server, EdgeKind.GRPC_IMPLEMENTS)
    assert "OrderService/GetOrder" in _methods(py_client, EdgeKind.GRPC_CALLS)
    assert "OrderService/GetOrder" in _methods(js_server, EdgeKind.GRPC_IMPLEMENTS)
    assert "OrderService/GetOrder" in _methods(ts_client, EdgeKind.GRPC_CALLS)
    assert "OrderService/GetOrder" in _methods(nest, EdgeKind.GRPC_IMPLEMENTS)
    assert "OrderService/WatchOrders" in _methods(nest, EdgeKind.GRPC_IMPLEMENTS)
    assert "OrderService/GetOrder" in _methods(nest, EdgeKind.GRPC_CALLS)


def test_graphql_schema_suffixes_and_extend() -> None:
    schema = extract_graphql_schema(_ctx("schema.graphql"))
    defined = _ops(schema, EdgeKind.GRAPHQL_DEFINES)
    assert {"Query.order", "Query.orders", "Query.orderStatus", "Mutation.createOrder", "Subscription.orderUpdated"} <= defined
    gql = extract_graphql_schema(_ctx("schema.gql"))
    assert "Query.ping" in _ops(gql, EdgeKind.GRAPHQL_DEFINES)
    graphqls = extract_graphql_schema(_ctx("schema.graphqls"))
    assert "Mutation.pingOrder" in _ops(graphqls, EdgeKind.GRAPHQL_DEFINES)


def test_jvm_graphql_resolvers() -> None:
    spring = extract_graphql_code(_ctx("OrderGraphqlController.java"))
    quarkus = extract_graphql_code(_ctx("QuarkusOrderApi.java"))
    dgs = extract_graphql_code(_ctx("DgsOrderFetcher.java"))
    spring_ops = _ops(spring, EdgeKind.GRAPHQL_RESOLVES)
    assert {"Query.order", "Query.orders", "Mutation.createOrder", "Subscription.orderUpdated", "Query.orderStatus"} <= spring_ops
    assert {"Query.order", "Mutation.createOrder"} <= _ops(quarkus, EdgeKind.GRAPHQL_RESOLVES)
    assert {"Query.order", "Mutation.createOrder", "Query.orderStatus"} <= _ops(dgs, EdgeKind.GRAPHQL_RESOLVES)


def test_js_and_python_graphql_resolvers() -> None:
    nest = extract_graphql_code(_ctx("orders.resolver.ts"))
    apollo = extract_graphql_code(_ctx("apollo_resolvers.js"))
    strawberry = extract_graphql_code(_ctx("strawberry_orders.py"))
    ariadne = extract_graphql_code(_ctx("ariadne_orders.py"))
    graphene = extract_graphql_code(_ctx("graphene_orders.py"))
    assert {"Query.order", "Query.orders", "Mutation.createOrder", "Subscription.orderUpdated"} <= _ops(
        nest, EdgeKind.GRAPHQL_RESOLVES
    )
    assert {"Query.order", "Query.orders", "Mutation.createOrder", "Subscription.orderUpdated"} <= _ops(
        apollo, EdgeKind.GRAPHQL_RESOLVES
    )
    strawberry_ops = _ops(strawberry, EdgeKind.GRAPHQL_RESOLVES)
    assert "Query.order" in strawberry_ops
    assert "Mutation.CreateOrder" in strawberry_ops or "Mutation.create_order" in strawberry_ops
    assert "Query.order" in _ops(ariadne, EdgeKind.GRAPHQL_RESOLVES)
    assert "Mutation.createOrder" in _ops(ariadne, EdgeKind.GRAPHQL_RESOLVES)
    assert "Query.order" in _ops(graphene, EdgeKind.GRAPHQL_RESOLVES)


def test_graphql_clients_and_operation_files() -> None:
    frontend = extract_graphql_code(_ctx("frontend_orders.tsx"))
    operations = extract_graphql_schema(_ctx("operations.graphql"))
    called = _ops(frontend, EdgeKind.GRAPHQL_CALLS)
    assert {"Query.order", "Mutation.createOrder"} <= called
    op_called = _ops(operations, EdgeKind.GRAPHQL_CALLS)
    assert {"Query.order", "Mutation.createOrder", "Subscription.orderUpdated"} <= op_called
    # Nested fields such as sku must not become operations.
    assert "Query.sku" not in called
    assert "Query.id" not in op_called


def test_pipeline_extracts_proto_and_graphql_files() -> None:
    proto = extract_file(_ctx("orders.proto"))
    schema = extract_file(_ctx("schema.graphql"))
    java = extract_rpc(_ctx("OrderGrpcService.java"))
    assert any(node.kind == NodeKind.GRPC_METHOD for node in proto.nodes)
    assert any(node.kind == NodeKind.GRAPHQL_OPERATION for node in schema.nodes)
    assert any(edge.kind == EdgeKind.GRPC_IMPLEMENTS for edge in java.edges)
