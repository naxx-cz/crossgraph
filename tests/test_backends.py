from __future__ import annotations

from pathlib import Path

from crossgraph.extract.backends import extract_backends
from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import extract_language, language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "backends-deep"


def _ctx(path: Path, repo: str = "sample") -> FileContext:
    source = path.read_text(encoding="utf-8")
    return FileContext(
        repo=repo,
        repo_root=path.parent,
        path=path,
        relative_path=path.name,
        language=language_for_path(path.name),
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def _endpoints(extraction) -> set[tuple[str, str]]:
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }


def _clients(extraction) -> set[tuple[str, str]]:
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_CLIENT_CALL
    }


def _tables(extraction) -> set[str]:
    return {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}


def test_fastapi_router_prefix_and_include_router() -> None:
    extraction = extract_backends(_ctx(FIXTURES / "fastapi_app.py"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/health") in endpoints
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("GET", "/api/orders/{}") in endpoints
    assert ("PUT", "/api/orders/{}") in endpoints
    assert ("PATCH", "/api/orders/{}") in endpoints
    assert ("DELETE", "/api/orders/{}") in endpoints


def test_flask_blueprint_prefix_and_verbs() -> None:
    extraction = extract_backends(_ctx(FIXTURES / "flask_app.py"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/ready") in endpoints
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("GET", "/api/orders/health") in endpoints
    assert ("POST", "/api/orders/submit") in endpoints
    assert ("PUT", "/api/orders/{}") in endpoints
    assert ("PATCH", "/api/orders/{}") in endpoints
    assert ("DELETE", "/api/orders/{}") in endpoints


def test_django_urls_drf_and_models() -> None:
    extraction = extract_file(_ctx(FIXTURES / "django_app.py"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/orders") in endpoints
    assert ("POST", "/orders") in endpoints
    assert ("GET", "/orders/{}") in endpoints
    assert ("PUT", "/orders/{}") in endpoints
    assert ("PATCH", "/orders/{}") in endpoints
    assert ("DELETE", "/orders/{}") in endpoints
    assert ("GET", "/legacy/orders/{}") in endpoints
    assert ("GET", "/invoices") in endpoints
    assert ("POST", "/invoices") in endpoints
    assert ("DELETE", "/invoices/{}") in endpoints
    assert "shop_orders" in _tables(extraction)


def test_python_http_clients() -> None:
    extraction = extract_backends(_ctx(FIXTURES / "python_clients.py"))
    clients = _clients(extraction)
    assert ("GET", "/api/orders/{}") in clients
    assert ("POST", "/api/orders") in clients
    assert ("PUT", "/api/orders/1") in clients or ("PUT", "/api/orders/{}") in clients
    assert ("PATCH", "/api/orders/1") in clients or ("PATCH", "/api/orders/{}") in clients
    assert ("DELETE", "/api/orders/1") in clients or ("DELETE", "/api/orders/{}") in clients
    assert ("GET", "/api/inventory/sku-1") in clients or ("GET", "/api/inventory/{}") in clients
    assert ("GET", "/api/billing/1") in clients or ("GET", "/api/billing/{}") in clients
    assert ("GET", "/api/inventory/sku-2") in clients or ("GET", "/api/inventory/{}") in clients


def test_celery_task_boundaries() -> None:
    extraction = extract_backends(_ctx(FIXTURES / "celery_app.py"))
    queues = {node.name for node in extraction.nodes if node.kind == NodeKind.RABBITMQ_QUEUE}
    assert "reserve_stock" in queues
    assert "orders.charge" in queues
    assert "orders.audit" in queues
    assert any(edge.kind == EdgeKind.RABBITMQ_CONSUMES for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.RABBITMQ_PUBLISHES for edge in extraction.edges)


def test_sqlalchemy_table_and_text_sql() -> None:
    extraction = extract_file(_ctx(FIXTURES / "sqlalchemy_models.py"))
    assert "orders" in _tables(extraction)
    assert any(edge.kind == EdgeKind.SQL_READS for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in extraction.edges)


def test_gin_group_prefixes() -> None:
    extraction = extract_backends(_ctx(FIXTURES / "gin_app.go"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/health") in endpoints
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("PUT", "/api/orders/{}") in endpoints
    assert ("PATCH", "/api/orders/{}") in endpoints
    assert ("DELETE", "/api/orders/{}") in endpoints


def test_echo_fiber_chi_and_net_http() -> None:
    echo = _endpoints(extract_backends(_ctx(FIXTURES / "echo_app.go")))
    assert ("GET", "/api/echo/orders") in echo
    assert ("POST", "/api/echo/orders") in echo
    assert ("DELETE", "/api/echo/orders/{}") in echo
    fiber = _endpoints(extract_backends(_ctx(FIXTURES / "fiber_app.go")))
    assert ("GET", "/api/fiber/orders") in fiber
    assert ("PATCH", "/api/fiber/orders/{}") in fiber
    chi = _endpoints(extract_backends(_ctx(FIXTURES / "chi_app.go")))
    assert ("GET", "/health") in chi
    assert ("GET", "/api/chi/orders") in chi
    assert ("POST", "/api/chi/orders") in chi
    assert ("PUT", "/api/chi/orders/{}") in chi
    assert ("ANY", "/ready") in chi
    assert ("GET", "/status") in chi


def test_go_http_clients_and_db() -> None:
    clients = _clients(extract_backends(_ctx(FIXTURES / "go_clients.go")))
    assert ("GET", "/api/orders") in clients
    assert ("POST", "/api/orders") in clients
    assert ("PUT", "/api/orders/1") in clients or ("PUT", "/api/orders/{}") in clients
    assert ("DELETE", "/api/orders/1") in clients or ("DELETE", "/api/orders/{}") in clients
    assert ("GET", "/api/inventory/sku-1") in clients or ("GET", "/api/inventory/{}") in clients
    assert ("PATCH", "/api/billing/1") in clients or ("PATCH", "/api/billing/{}") in clients
    extraction = extract_file(_ctx(FIXTURES / "go_db.go"))
    tables = _tables(extraction)
    assert "inventory" in tables
    assert "inventory_audit" in tables
    assert any(edge.kind == EdgeKind.SQL_READS for edge in extraction.edges)
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in extraction.edges)


def test_aspnet_controller_token_and_minimal_apis() -> None:
    controller = _endpoints(extract_backends(_ctx(FIXTURES / "OrdersController.cs")))
    assert ("GET", "/api/Orders") in controller
    assert ("POST", "/api/Orders") in controller
    assert ("GET", "/api/Orders/{}") in controller
    assert ("PUT", "/api/Orders/{}") in controller
    assert ("PATCH", "/api/Orders/{}") in controller
    assert ("DELETE", "/api/Orders/{}") in controller
    minimal = _endpoints(extract_backends(_ctx(FIXTURES / "MinimalApi.cs")))
    assert ("GET", "/health") in minimal
    assert ("GET", "/api/minimal/orders") in minimal
    assert ("POST", "/api/minimal/orders") in minimal
    assert ("PUT", "/api/minimal/orders/{}") in minimal
    assert ("PATCH", "/api/minimal/orders/{}") in minimal
    assert ("DELETE", "/api/minimal/orders/{}") in minimal


def test_csharp_http_clients_efcore_messaging() -> None:
    clients = _clients(extract_backends(_ctx(FIXTURES / "OrdersClient.cs")))
    assert ("GET", "/api/orders") in clients
    assert ("POST", "/api/orders") in clients
    assert ("PUT", "/api/orders/1") in clients or ("PUT", "/api/orders/{}") in clients
    assert ("DELETE", "/api/orders/1") in clients or ("DELETE", "/api/orders/{}") in clients
    assert ("PATCH", "/api/orders/1") in clients or ("PATCH", "/api/orders/{}") in clients
    assert ("GET", "/api/inventory/{}") in clients
    ef = extract_file(_ctx(FIXTURES / "BillingContext.cs"))
    tables = _tables(ef)
    assert "billing" in tables
    assert "orders" in tables
    assert any(edge.kind == EdgeKind.SQL_READS for edge in ef.edges)
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in ef.edges)
    messaging = extract_backends(_ctx(FIXTURES / "OrderConsumer.cs"))
    queues = {node.name for node in messaging.nodes if node.kind == NodeKind.RABBITMQ_QUEUE}
    topics = {node.name for node in messaging.nodes if node.kind == NodeKind.KAFKA_TOPIC}
    assert "OrderCreated" in queues
    assert "ReserveInventory" in queues
    assert "billing-events" in topics
    assert "order-events" in topics
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in messaging.edges)
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in messaging.edges)


def test_csharp_symbol_fallback_without_grammar(monkeypatch) -> None:
    monkeypatch.setattr("crossgraph.extract.languages.get_grammar", lambda _name: None)
    extraction = extract_language(_ctx(FIXTURES / "OrdersController.cs"))
    names = {(node.name, node.symbol_kind) for node in extraction.nodes if node.kind == NodeKind.SYMBOL}
    assert ("OrdersController", "class") in names
    assert ("List", "method") in names
