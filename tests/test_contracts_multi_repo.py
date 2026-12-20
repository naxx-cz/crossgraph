from __future__ import annotations

import shutil
from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import reindex_workspace, scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "contracts-multi-repo"


def test_soap_and_avro_cross_repo_trace_and_blast_radius(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        operations = {node.name: node for node in store.list_nodes(kind=NodeKind.SOAP_OPERATION)}
        assert "OrderPort/GetOrder" in operations
        assert "OrderPort/GetInventory" in operations

        get_order = operations["OrderPort/GetOrder"]
        get_inventory = operations["OrderPort/GetInventory"]

        defines = store.list_edges(kind=EdgeKind.SOAP_DEFINES)
        implements = store.list_edges(kind=EdgeKind.SOAP_IMPLEMENTS)
        calls = store.list_edges(kind=EdgeKind.SOAP_CALLS)
        assert defines and implements and calls

        define_repos = {
            store.get_node(edge.src).repo
            for edge in defines
            if store.get_node(edge.src) and edge.dst == get_order.id
        }
        impl_repos = {
            store.get_node(edge.src).repo
            for edge in implements
            if store.get_node(edge.src) and edge.dst == get_order.id
        }
        call_repos = {
            store.get_node(edge.src).repo
            for edge in calls
            if store.get_node(edge.src) and edge.dst == get_order.id
        }
        assert "contracts" in define_repos
        assert "soap-server" in impl_repos
        assert "soap-client" in call_repos

        inventory_impl = {
            store.get_node(edge.src).repo
            for edge in implements
            if store.get_node(edge.src) and edge.dst == get_inventory.id
        }
        assert "soap-server" in inventory_impl

        schemas = {node.qualified_name: node for node in store.list_nodes(kind=NodeKind.SCHEMA_TYPE)}
        assert "avro:com.example.orders.OrderEvent" in schemas
        assert "xsd:http://example.com/orders:Order" in schemas
        event = schemas["avro:com.example.orders.OrderEvent"]
        schema_defines = store.list_edges(kind=EdgeKind.SCHEMA_DEFINES)
        schema_uses = store.list_edges(kind=EdgeKind.SCHEMA_USES)
        assert schema_defines and schema_uses
        define_schema_repos = {
            store.get_node(edge.src).repo
            for edge in schema_defines
            if store.get_node(edge.src) and edge.dst == event.id
        }
        use_schema_repos = {
            store.get_node(edge.src).repo
            for edge in schema_uses
            if store.get_node(edge.src) and edge.dst == event.id
        }
        assert "contracts" in define_schema_repos
        assert "soap-server" in use_schema_repos
        assert "soap-client" in use_schema_repos

        queries = QueryService(store)
        soap_boundaries = queries.list_boundaries(kind=NodeKind.SOAP_OPERATION)
        assert any(item["name"] == "OrderPort/GetOrder" for item in soap_boundaries)
        schema_boundaries = queries.list_boundaries(kind="schema_type")
        assert any(item["qualified_name"] == "avro:com.example.orders.OrderEvent" for item in schema_boundaries)

        soap_trace = queries.trace_cross_repo("OrderPort/GetOrder")
        assert "error" not in soap_trace
        assert "contracts" in soap_trace["repos"]
        assert "soap-server" in soap_trace["repos"]
        assert "soap-client" in soap_trace["repos"]

        soap_blast = queries.blast_radius("OrderPort/GetOrder")
        soap_affected = set(soap_blast["affected_repos"])
        assert {"contracts", "soap-server", "soap-client"} <= soap_affected

        schema_trace = queries.trace_cross_repo("avro:com.example.orders.OrderEvent")
        assert "contracts" in schema_trace["repos"]
        assert "soap-server" in schema_trace["repos"]
        assert "soap-client" in schema_trace["repos"]

        schema_blast = queries.blast_radius("avro:com.example.orders.OrderEvent")
        schema_affected = set(schema_blast["affected_repos"])
        assert {"contracts", "soap-server", "soap-client"} <= schema_affected
        blast_kinds = {node["kind"] for node in schema_blast["nodes"]}
        assert NodeKind.KAFKA_TOPIC in blast_kinds or "kafka_topic" in blast_kinds
        topic_names = {
            node["name"] for node in schema_blast["nodes"] if node["kind"] == NodeKind.KAFKA_TOPIC
        }
        assert "order-events" in topic_names
    finally:
        store.close()


def test_incremental_scan_picks_up_modified_wsdl(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    for child in FIXTURE.iterdir():
        target = workspace / child.name
        if child.is_dir():
            shutil.copytree(child, target)
        else:
            target.write_text(child.read_text(encoding="utf-8"), encoding="utf-8")
    db_path = tmp_path / "graph.db"
    config_path = workspace / "crossgraph.yaml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace(
            "sqlite:///./.crossgraph/graph.db",
            f"sqlite:///{db_path}",
        ),
        encoding="utf-8",
    )
    config = load_config(config_path=config_path)
    first = reindex_workspace(config=config, db_url=f"sqlite:///{db_path}")
    first.store.close()

    wsdl = workspace / "contracts" / "orders.wsdl"
    wsdl.write_text(
        wsdl.read_text(encoding="utf-8").replace(
            "</wsdl:portType>",
            """    <wsdl:operation name="CancelOrder">
      <wsdl:input message="tns:GetOrderRequest"/>
    </wsdl:operation>
  </wsdl:portType>""",
        ),
        encoding="utf-8",
    )
    second = reindex_workspace(config=config, db_url=f"sqlite:///{db_path}")
    try:
        assert second.stats.files_modified >= 1
        operations = {node.name for node in second.store.list_nodes(kind=NodeKind.SOAP_OPERATION)}
        assert "OrderPort/CancelOrder" in operations
        assert "OrderPort/GetOrder" in operations
    finally:
        second.store.close()
