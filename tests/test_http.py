from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.http import extract_http
from crossgraph.extract.languages import language_for_path
from crossgraph.http_paths import normalize_path, paths_match
from crossgraph.models import NodeKind

FIXTURES = Path(__file__).parent / "fixtures"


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


def _endpoints(path: Path) -> set[tuple[str, str]]:
    extraction = extract_http(_ctx(path))
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }


def _clients(path: Path) -> set[tuple[str, str]]:
    extraction = extract_http(_ctx(path))
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_CLIENT_CALL
    }


def test_path_normalization() -> None:
    assert normalize_path("/api/orders/{id}") == "/api/orders/{}"
    assert normalize_path("/api/orders/:id") == "/api/orders/{}"
    assert normalize_path("/api/orders/${id}") == "/api/orders/{}"
    assert normalize_path("/${api.prefix}/orders") == "/${api.prefix}/orders"
    assert paths_match("/api/orders/${id}", "/api/orders/{id}")
    assert paths_match("/api/inventory/sku-1", "/api/inventory/{}")
    assert not paths_match("/api/inventory/sku-1", "/api/inventory")
    assert not paths_match("/api/orders", "/api/orders/{}")


def test_spring_endpoints_and_feign_client() -> None:
    endpoints = _endpoints(
        FIXTURES / "multi-repo/order-service/src/main/java/com/example/orders/OrderController.java"
    )
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints
    assert ("GET", "/api/orders/{}") in endpoints
    assert ("ANY", "/api/orders/api/orders") not in endpoints
    assert ("ANY", "/api/orders") not in endpoints
    clients = _clients(
        FIXTURES / "multi-repo/order-service/src/main/java/com/example/orders/InventoryClient.java"
    )
    assert ("GET", "/api/inventory/{}") in clients


def test_fastapi_and_frontend_clients() -> None:
    endpoints = _endpoints(FIXTURES / "multi-repo/inventory-service/app/main.py")
    assert ("GET", "/api/inventory/{}") in endpoints
    clients = _clients(FIXTURES / "multi-repo/frontend/src/api/orders.ts")
    assert ("GET", "/api/orders") in clients
    assert ("POST", "/api/orders") in clients
    assert ("GET", "/api/orders/{}") in clients


def test_flask_express_nest_gin_echo() -> None:
    assert ("GET", "/health") in _endpoints(FIXTURES / "languages/python/flask_app.py")
    assert ("POST", "/orders") in _endpoints(FIXTURES / "languages/python/flask_app.py")
    assert ("GET", "/api/express/orders") in _endpoints(FIXTURES / "languages/node/express_app.js")
    nest = _endpoints(FIXTURES / "languages/node/orders.controller.ts")
    assert ("GET", "/api/nest/orders") in nest
    assert ("POST", "/api/nest/orders") in nest
    gin = _endpoints(FIXTURES / "multi-repo/fulfillment/main.go")
    assert ("GET", "/health") in gin
    assert ("POST", "/fulfill") in gin
    echo = _endpoints(FIXTURES / "languages/go/echo_server.go")
    assert ("GET", "/api/echo/orders") in echo
