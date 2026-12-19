from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import extract_language, language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.extract.treesitter import grammar_status
from crossgraph.models import NodeKind, SymbolKind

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


def test_grammars_load() -> None:
    status = grammar_status()
    for name in ("python", "javascript", "typescript", "tsx", "java", "go", "csharp", "kotlin"):
        assert status[name] is True


def test_python_symbols() -> None:
    extraction = extract_language(_ctx(FIXTURES / "multi-repo/inventory-service/app/main.py"))
    names = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.SYMBOL}
    assert "get_inventory" in names
    assert "reserve_inventory" in names


def test_java_symbols() -> None:
    extraction = extract_language(
        _ctx(FIXTURES / "multi-repo/order-service/src/main/java/com/example/orders/OrderController.java")
    )
    symbols = [node for node in extraction.nodes if node.kind == NodeKind.SYMBOL]
    kinds = {(node.name, node.symbol_kind) for node in symbols}
    assert ("OrderController", SymbolKind.CLASS) in kinds
    assert ("list", SymbolKind.METHOD) in kinds
    assert ("create", SymbolKind.METHOD) in kinds


def test_typescript_and_tsx_symbols() -> None:
    ts = extract_language(_ctx(FIXTURES / "multi-repo/frontend/src/api/orders.ts"))
    tsx = extract_language(_ctx(FIXTURES / "multi-repo/frontend/src/components/OrderList.tsx"))
    ts_names = {node.name for node in ts.nodes if node.kind == NodeKind.SYMBOL}
    tsx_names = {node.name for node in tsx.nodes if node.kind == NodeKind.SYMBOL}
    assert "listOrders" in ts_names
    assert "Order" in ts_names
    assert "OrderList" in tsx_names


def test_go_symbols() -> None:
    extraction = extract_language(_ctx(FIXTURES / "multi-repo/fulfillment/main.go"))
    names = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.SYMBOL}
    assert "FulfillmentServer" in names
    assert "FulfillmentServer.Health" in names
    assert "health" in names
    assert "main" in names


def test_csharp_symbols() -> None:
    extraction = extract_file(_ctx(FIXTURES / "languages/csharp/OrdersController.cs"))
    names = {(node.name, node.symbol_kind) for node in extraction.nodes if node.kind == NodeKind.SYMBOL}
    assert ("OrdersController", SymbolKind.CLASS) in names
    assert ("IOrderService", SymbolKind.INTERFACE) in names
    assert ("List", SymbolKind.METHOD) in names
    endpoints = [node.extra.get("path") for node in extraction.nodes if node.kind == NodeKind.HTTP_ENDPOINT]
    assert "/api/orders" in endpoints


def test_kotlin_symbols() -> None:
    extraction = extract_file(_ctx(FIXTURES / "languages/kotlin/OrderController.kt"))
    names = {(node.name, node.symbol_kind) for node in extraction.nodes if node.kind == NodeKind.SYMBOL}
    assert ("OrderController", SymbolKind.CLASS) in names
    assert ("OrderRepository", SymbolKind.INTERFACE) in names
    assert ("list", SymbolKind.METHOD) in names
    endpoints = [node.extra.get("path") for node in extraction.nodes if node.kind == NodeKind.HTTP_ENDPOINT]
    assert "/api/kotlin-orders/open" in endpoints
