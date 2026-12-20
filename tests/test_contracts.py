from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.contracts.extract import extract_contracts
from crossgraph.extract.contracts.schemas import (
    extract_avro,
    extract_json_schema,
    extract_schema_code,
)
from crossgraph.extract.contracts.soap import extract_soap_code, extract_wsdl, extract_xsd
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file, is_indexable_file
from crossgraph.models import EdgeKind, NodeKind

MULTI = Path(__file__).parent / "fixtures" / "contracts-multi-repo"
DEEP = Path(__file__).parent / "fixtures" / "contracts-deep"


def _ctx(path: Path, source: str | None = None, repo: str = "sample") -> FileContext:
    text = source if source is not None else path.read_text(encoding="utf-8")
    return FileContext(
        repo=repo,
        repo_root=path.parent,
        path=path,
        relative_path=path.name,
        language=language_for_path(path.name),
        source=text,
        source_bytes=text.encode("utf-8"),
    )


def _soap_names(extraction, kind: EdgeKind) -> set[str]:
    ids = {edge.dst for edge in extraction.edges if edge.kind == kind}
    return {node.name for node in extraction.nodes if node.id in ids and node.kind == NodeKind.SOAP_OPERATION}


def _schema_keys(extraction, kind: EdgeKind) -> set[str]:
    ids = {edge.dst for edge in extraction.edges if edge.kind == kind}
    return {
        node.qualified_name
        for node in extraction.nodes
        if node.id in ids and node.kind == NodeKind.SCHEMA_TYPE
    }


def test_wsdl_operations_and_soap_actions() -> None:
    extraction = extract_wsdl(_ctx(MULTI / "contracts" / "orders.wsdl"))
    names = {node.name for node in extraction.nodes if node.kind == NodeKind.SOAP_OPERATION}
    assert "OrderPort/GetOrder" in names
    assert "OrderPort/GetInventory" in names
    get_order = next(node for node in extraction.nodes if node.name == "OrderPort/GetOrder")
    assert get_order.extra["namespace"] == "http://example.com/orders"
    assert get_order.extra["soap_action"] == "http://example.com/orders/GetOrder"
    assert "{http://example.com/orders}GetOrderRequest" in get_order.extra["aliases"]
    assert any(edge.kind == EdgeKind.SOAP_DEFINES for edge in extraction.edges)


def test_xsd_top_level_types() -> None:
    extraction = extract_xsd(_ctx(MULTI / "contracts" / "orders.xsd"))
    keys = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.SCHEMA_TYPE}
    assert "xsd:http://example.com/orders:GetOrderRequest" in keys
    assert "xsd:http://example.com/orders:Order" in keys
    assert "xsd:http://example.com/orders:OrderStatus" in keys
    assert any(edge.kind == EdgeKind.SCHEMA_DEFINES for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.SCHEMA_USES for edge in extraction.edges)


def test_spring_ws_and_jaxws_server() -> None:
    spring = extract_soap_code(
        _ctx(MULTI / "soap-server" / "src/main/java/com/example/orders/OrderEndpoint.java")
    )
    assert "{http://example.com/orders}GetOrderRequest" in _soap_names(spring, EdgeKind.SOAP_IMPLEMENTS)
    jaxws = extract_soap_code(
        _ctx(MULTI / "soap-server" / "src/main/java/com/example/orders/InventoryWebService.java")
    )
    assert "OrderPort/GetInventory" in _soap_names(jaxws, EdgeKind.SOAP_IMPLEMENTS)


def test_spring_ws_client_and_jaxws_client() -> None:
    client = extract_soap_code(
        _ctx(MULTI / "soap-client" / "src/main/java/com/example/client/OrderSoapClient.java")
    )
    called = _soap_names(client, EdgeKind.SOAP_CALLS)
    assert any(name.endswith("GetOrderRequest") or "GetOrderRequest" in name for name in called)
    jaxws = extract_soap_code(_ctx(DEEP / "OrderJaxWsClient.java"))
    assert "OrderPort/GetOrder" in _soap_names(jaxws, EdgeKind.SOAP_CALLS)


def test_wcf_service_contract() -> None:
    extraction = extract_soap_code(_ctx(DEEP / "InventoryService.cs"))
    assert "InventoryPort/Reserve" in _soap_names(extraction, EdgeKind.SOAP_IMPLEMENTS)


def test_avro_record_and_nested_refs() -> None:
    extraction = extract_avro(_ctx(MULTI / "contracts" / "OrderEvent.avsc"))
    keys = _schema_keys(extraction, EdgeKind.SCHEMA_DEFINES)
    assert "avro:com.example.orders.OrderEvent" in keys
    used = _schema_keys(extraction, EdgeKind.SCHEMA_USES)
    assert "avro:com.example.orders.Address" in used


def test_avro_idl_protocol_and_records() -> None:
    extraction = extract_avro(_ctx(DEEP / "orders.avdl"))
    keys = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.SCHEMA_TYPE}
    assert "avro:com.example.billing.Invoice" in keys
    assert "avro:com.example.billing.Money" in keys
    assert "avro:com.example.billing.BillingProtocol" in keys


def test_json_schema_id_title_and_refs() -> None:
    extraction = extract_json_schema(_ctx(MULTI / "contracts" / "order.schema.json"))
    defined = _schema_keys(extraction, EdgeKind.SCHEMA_DEFINES)
    assert "jsonschema:https://example.com/schemas/order.json" in defined
    used = _schema_keys(extraction, EdgeKind.SCHEMA_USES)
    assert "jsonschema:address" in used
    node = next(
        item
        for item in extraction.nodes
        if item.qualified_name == "jsonschema:https://example.com/schemas/order.json"
    )
    assert "id" in node.extra["properties"]
    assert node.extra["draft"] == "2020-12"


def test_kafka_avro_code_uses_schema_type() -> None:
    producer = extract_schema_code(
        _ctx(MULTI / "soap-server" / "src/main/java/com/example/orders/OrderEventProducer.java")
    )
    used = _schema_keys(producer, EdgeKind.SCHEMA_USES)
    assert "avro:com.example.orders.avro.OrderEvent" in used or "avro:OrderEvent" in used
    consumer = extract_schema_code(
        _ctx(MULTI / "soap-client" / "src/main/java/com/example/client/OrderEventConsumer.java")
    )
    used_consumer = _schema_keys(consumer, EdgeKind.SCHEMA_USES)
    assert "avro:OrderEvent" in used_consumer or any(key.endswith("OrderEvent") for key in used_consumer)


def test_pipeline_indexes_contract_files() -> None:
    wsdl = MULTI / "contracts" / "orders.wsdl"
    avsc = MULTI / "contracts" / "OrderEvent.avsc"
    schema = MULTI / "contracts" / "order.schema.json"
    assert is_indexable_file(wsdl, "orders.wsdl")
    assert is_indexable_file(avsc, "OrderEvent.avsc")
    assert is_indexable_file(schema, "order.schema.json")
    extraction = extract_file(_ctx(wsdl))
    assert any(node.kind == NodeKind.SOAP_OPERATION for node in extraction.nodes)
    contracts = extract_contracts(_ctx(avsc))
    assert any(node.kind == NodeKind.SCHEMA_TYPE for node in contracts.nodes)
