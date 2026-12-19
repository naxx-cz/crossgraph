from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.openapi import extract_openapi
from crossgraph.extract.pipeline import extract_file
from crossgraph.extract.web import extract_web
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "web-deep"


def _ctx(path: Path, repo_root: Path | None = None, repo: str = "sample") -> FileContext:
    source = path.read_text(encoding="utf-8")
    root = repo_root or path.parent
    relative = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
    return FileContext(
        repo=repo,
        repo_root=root,
        path=path,
        relative_path=relative,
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


def test_openapi_v3_servers_and_paths() -> None:
    extraction = extract_openapi(_ctx(FIXTURES / "openapi.yaml"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("GET", "/api/orders/{}") in endpoints
    assert ("DELETE", "/api/orders/{}") in endpoints
    assert any(edge.kind == EdgeKind.OPENAPI_DEFINES for edge in extraction.edges)
    get_orders = next(
        node
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_ENDPOINT and node.extra.get("path") == "/api/orders" and node.extra.get("method") == "GET"
    )
    assert get_orders.extra.get("contract") is True
    assert get_orders.extra.get("operation_id") == "listOrders"


def test_swagger_v2_base_path() -> None:
    extraction = extract_openapi(_ctx(FIXTURES / "swagger.json"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/api/inventory/{}") in endpoints
    assert ("HEAD", "/api/inventory/{}") in endpoints
    assert any(node.extra.get("framework") == "swagger" for node in extraction.nodes)


def test_nestjs_controller_http_service_and_patterns() -> None:
    extraction = extract_file(_ctx(FIXTURES / "orders.controller.ts"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("GET", "/api/orders/{}") in endpoints
    assert ("PUT", "/api/orders/{}") in endpoints
    assert ("PATCH", "/api/orders/{}") in endpoints
    assert ("DELETE", "/api/orders/{}") in endpoints
    assert ("ANY", "/api/orders/health") in endpoints
    clients = _clients(extraction)
    assert ("GET", "/api/inventory/{}") in clients
    topics = {node.name for node in extraction.nodes if node.kind == NodeKind.KAFKA_TOPIC}
    assert "orders.lookup" in topics
    assert "orders.created" in topics
    assert extraction.edges


def test_express_prefix_resolution() -> None:
    extraction = extract_web(_ctx(FIXTURES / "express_prefixed.js"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("GET", "/api/orders/{}") in endpoints
    assert ("GET", "/health") in endpoints


def test_fastify_route_object_and_register_prefix() -> None:
    extraction = extract_web(_ctx(FIXTURES / "fastify_app.js"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/health") in endpoints
    assert ("POST", "/orders") in endpoints
    assert ("GET", "/api/orders/{}") in endpoints
    assert ("DELETE", "/api/orders/{}") in endpoints


def test_hono_base_path() -> None:
    extraction = extract_web(_ctx(FIXTURES / "hono_app.ts"))
    endpoints = _endpoints(extraction)
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("GET", "/api/orders/{}") in endpoints
    assert ("PATCH", "/api/orders/{}") in endpoints


def test_nextjs_app_and_pages_routes() -> None:
    app_list = extract_web(_ctx(FIXTURES / "app/api/orders/route.ts", repo_root=FIXTURES))
    assert ("GET", "/api/orders") in _endpoints(app_list)
    assert ("POST", "/api/orders") in _endpoints(app_list)
    app_item = extract_web(_ctx(FIXTURES / "app/api/orders/[id]/route.ts", repo_root=FIXTURES))
    assert ("GET", "/api/orders/{}") in _endpoints(app_item)
    assert ("DELETE", "/api/orders/{}") in _endpoints(app_item)
    pages = extract_web(_ctx(FIXTURES / "pages/api/inventory/[sku].ts", repo_root=FIXTURES))
    endpoints = _endpoints(pages)
    assert ("GET", "/api/inventory/{}") in endpoints
    assert ("PUT", "/api/inventory/{}") in endpoints


def test_angular_http_client() -> None:
    extraction = extract_web(_ctx(FIXTURES / "angular_orders.service.ts"))
    clients = _clients(extraction)
    assert ("GET", "/api/orders") in clients
    assert ("POST", "/api/orders") in clients
    assert ("GET", "/api/orders/{}") in clients
    assert ("PATCH", "/api/orders/{}") in clients
    assert ("DELETE", "/api/orders/{}") in clients


def test_axios_base_url_and_imported_constant() -> None:
    extraction = extract_web(_ctx(FIXTURES / "axios_client.ts", repo_root=FIXTURES))
    clients = _clients(extraction)
    assert ("GET", "/api/orders") in clients
    assert ("POST", "/api/orders") in clients
    assert ("GET", "/api/orders/{}") in clients


def test_fetch_ky_ofetch_templates_and_methods() -> None:
    extraction = extract_web(_ctx(FIXTURES / "fetch_clients.ts"))
    clients = _clients(extraction)
    assert ("GET", "/api/orders") in clients
    assert ("POST", "/api/orders") in clients
    assert ("GET", "/api/orders/{}") in clients
    assert ("GET", "/api/inventory/{}") in clients
    assert ("GET", "/api/health") in clients


def test_tanstack_query_and_swr_preserve_caller() -> None:
    extraction = extract_file(_ctx(FIXTURES / "OrderBoard.tsx"))
    clients = [node for node in extraction.nodes if node.kind == NodeKind.HTTP_CLIENT_CALL]
    paths = {(str(node.extra.get("method")), str(node.extra.get("path"))) for node in clients}
    assert ("GET", "/api/orders") in paths
    assert ("POST", "/api/orders") in paths
    assert ("GET", "/api/inventory/{}") in paths
    assert ("GET", "/api/orders/{}") in paths
    callers = {node.extra.get("caller_id") for node in clients if node.extra.get("caller_id")}
    assert any(caller and "OrderBoard" in caller for caller in callers)
    assert any(caller and "useOrder" in caller for caller in callers)
    assert any(caller and "useInventory" in caller for caller in callers)
