from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "rpc-multi-repo"


def test_grpc_and_graphql_cross_repo_links(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        methods = {node.qualified_name: node for node in store.list_nodes(kind=NodeKind.GRPC_METHOD)}
        assert "orders.v1.OrderService/GetOrder" in methods
        method = methods["orders.v1.OrderService/GetOrder"]
        assert method.name == "OrderService/GetOrder"

        implements = store.list_edges(kind=EdgeKind.GRPC_IMPLEMENTS)
        calls = store.list_edges(kind=EdgeKind.GRPC_CALLS)
        defines = store.list_edges(kind=EdgeKind.GRPC_DEFINES)
        assert implements and calls and defines

        impl_repos = {
            store.get_node(edge.src).repo
            for edge in implements
            if store.get_node(edge.src) and edge.dst == method.id
        }
        call_repos = {
            store.get_node(edge.src).repo
            for edge in calls
            if store.get_node(edge.src) and edge.dst == method.id
        }
        define_repos = {
            store.get_node(edge.src).repo
            for edge in defines
            if store.get_node(edge.src) and edge.dst == method.id
        }
        assert "java-orders" in impl_repos
        assert "go-gateway" in call_repos
        assert "python-inventory" in call_repos
        assert "contracts" in define_repos

        operations = {node.name: node for node in store.list_nodes(kind=NodeKind.GRAPHQL_OPERATION)}
        assert "Query.order" in operations
        assert "Mutation.createOrder" in operations
        resolves = store.list_edges(kind=EdgeKind.GRAPHQL_RESOLVES)
        gql_calls = store.list_edges(kind=EdgeKind.GRAPHQL_CALLS)
        gql_defines = store.list_edges(kind=EdgeKind.GRAPHQL_DEFINES)
        query_id = operations["Query.order"].id
        mutation_id = operations["Mutation.createOrder"].id
        resolve_repos = {
            store.get_node(edge.src).repo
            for edge in resolves
            if store.get_node(edge.src) and edge.dst == query_id
        }
        call_gql_repos = {
            store.get_node(edge.src).repo
            for edge in gql_calls
            if store.get_node(edge.src) and edge.dst in {query_id, mutation_id}
        }
        define_gql_repos = {
            store.get_node(edge.src).repo
            for edge in gql_defines
            if store.get_node(edge.src) and edge.dst == query_id
        }
        assert "java-orders" in resolve_repos
        assert "apollo-orders" in resolve_repos
        assert "frontend" in call_gql_repos
        assert "contracts" in define_gql_repos

        queries = QueryService(store)
        grpc_boundaries = queries.list_boundaries(kind=NodeKind.GRPC_METHOD)
        assert any(item["name"] == "OrderService/GetOrder" for item in grpc_boundaries)
        gql_boundaries = queries.list_boundaries(kind="graphql_operation")
        assert any(item["name"] == "Query.order" for item in gql_boundaries)

        grpc_trace = queries.trace_cross_repo("OrderService/GetOrder")
        assert "java-orders" in grpc_trace["repos"]
        assert "go-gateway" in grpc_trace["repos"] or "python-inventory" in grpc_trace["repos"]

        grpc_blast = queries.blast_radius("OrderService/GetOrder")
        grpc_affected = set(grpc_blast["affected_repos"])
        assert {"java-orders", "go-gateway", "python-inventory", "contracts"} <= grpc_affected

        query_blast = queries.blast_radius("Query.order")
        query_affected = set(query_blast["affected_repos"])
        assert "frontend" in query_affected
        assert "java-orders" in query_affected
        assert "apollo-orders" in query_affected
        assert "contracts" in query_affected

        mutation_blast = queries.blast_radius("Mutation.createOrder")
        mutation_affected = set(mutation_blast["affected_repos"])
        assert "frontend" in mutation_affected
        assert "java-orders" in mutation_affected or "apollo-orders" in mutation_affected
    finally:
        store.close()
