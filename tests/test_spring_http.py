from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.extract.base import FileContext
from crossgraph.extract.http import extract_http
from crossgraph.extract.languages import language_for_path
from crossgraph.http_paths import normalize_path
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures"
SPRING = FIXTURES / "spring-http"
MULTI = FIXTURES / "spring-http-multi-repo"


def _ctx(path: Path, repo_root: Path, repo: str = "spring-http") -> FileContext:
    source = path.read_text(encoding="utf-8")
    return FileContext(
        repo=repo,
        repo_root=repo_root,
        path=path,
        relative_path=path.relative_to(repo_root).as_posix(),
        language=language_for_path(path.name),
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def _endpoints(path: Path, repo_root: Path = SPRING) -> set[tuple[str, str]]:
    extraction = extract_http(_ctx(path, repo_root))
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }


def _clients(path: Path, repo_root: Path = SPRING) -> set[tuple[str, str]]:
    extraction = extract_http(_ctx(path, repo_root))
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_CLIENT_CALL
    }


def test_placeholder_normalization_keeps_unresolved_spring_keys() -> None:
    assert normalize_path("/api/orders/${id}") == "/api/orders/{}"
    assert normalize_path("/${api.prefix}/orders") == "/${api.prefix}/orders"


def test_spring_controller_arrays_placeholders_and_constants() -> None:
    endpoints = _endpoints(SPRING / "src/main/java/com/example/catalog/CatalogController.java")
    assert ("GET", "/svc/api/items") in endpoints
    assert ("GET", "/svc/legacy/items") in endpoints
    assert ("GET", "/svc/api/items/{}") in endpoints
    assert ("POST", "/svc/api/items") in endpoints
    assert ("PUT", "/svc/api/items/{}") in endpoints
    assert ("PATCH", "/svc/api/items/{}") in endpoints
    assert ("DELETE", "/svc/api/items/{}") in endpoints
    assert ("GET", "/svc/api/items/search") in endpoints
    assert ("POST", "/svc/api/items/search") in endpoints
    assert ("ANY", "/svc/api/items") not in endpoints


def test_spring_feign_http_exchange_and_clients() -> None:
    feign = _clients(SPRING / "src/main/java/com/example/catalog/CatalogClient.java")
    assert ("GET", "/api/inventory/{}") in feign
    assert ("POST", "/api/inventory") in feign
    assert ("DELETE", "/api/inventory/{}") in feign

    exchange = _clients(SPRING / "src/main/java/com/example/catalog/InventoryApi.java")
    assert ("GET", "/api/inventory/{}") in exchange
    assert ("POST", "/api/inventory") in exchange

    gateway = _clients(SPRING / "src/main/java/com/example/catalog/CatalogGateway.java")
    assert ("GET", "/svc/api/items/{}") in gateway
    assert ("POST", "/svc/api/items") in gateway
    assert ("PUT", "/svc/api/items/{}") in gateway
    assert ("PATCH", "/svc/api/items/{}") in gateway
    assert ("DELETE", "/svc/api/items/{}") in gateway


def test_spring_webflux_functional_routes_and_kotlin() -> None:
    routes = _endpoints(SPRING / "src/main/java/com/example/catalog/CatalogRoutes.java")
    assert ("GET", "/svc/fn/items") in routes
    assert ("POST", "/svc/fn/items") in routes
    assert ("GET", "/svc/fn/admin/health") in routes

    kotlin = SPRING / "src/main/kotlin/com/example/catalog/CatalogApi.kt"
    assert ("GET", "/svc/api/kotlin-items/open") in _endpoints(kotlin)
    clients = _clients(kotlin)
    assert ("GET", "/api/inventory/{}") in clients
    assert ("GET", "/api/inventory/legacy/{}") in clients


def test_unresolved_placeholder_stays_normalized(tmp_path: Path) -> None:
    source = """
@RestController
@RequestMapping("${missing.prefix}/orders")
public class Orders {
    @GetMapping("/{id}")
    public String get() { return "ok"; }
}
"""
    path = tmp_path / "Orders.java"
    path.write_text(source, encoding="utf-8")
    extraction = extract_http(_ctx(path, tmp_path, repo="tmp"))
    paths = {
        str(node.extra.get("path"))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }
    assert "/${missing.prefix}/orders/{}" in paths


def test_spring_feign_cross_repo_link_and_impact_diff(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'spring-http.db'}"
    config = load_config(config_path=MULTI / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        endpoints = {
            (node.repo, node.extra.get("method"), node.extra.get("path"))
            for node in store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)
        }
        assert ("catalog-service", "GET", "/svc/api/items") in endpoints
        assert ("catalog-service", "GET", "/svc/api/items/{}") in endpoints
        assert ("catalog-service", "POST", "/svc/api/items") in endpoints

        clients = {
            (node.repo, node.extra.get("method"), node.extra.get("path"), node.extra.get("client"))
            for node in store.list_nodes(kind=NodeKind.HTTP_CLIENT_CALL)
        }
        assert ("order-service", "GET", "/svc/api/items", "feign") in clients
        assert ("order-service", "GET", "/svc/api/items/{}", "feign") in clients
        assert ("order-service", "POST", "/svc/api/items", "feign") in clients
        assert ("order-service", "GET", "/svc/api/items/{}", "spring-restclient") in clients

        http_calls = store.list_edges(kind=EdgeKind.HTTP_CALLS)
        linked = []
        for edge in http_calls:
            src = store.get_node(edge.src)
            dst = store.get_node(edge.dst)
            if src and dst:
                linked.append((src.repo, dst.repo, dst.extra.get("method"), dst.extra.get("path")))
        assert ("order-service", "catalog-service", "GET", "/svc/api/items") in linked
        assert ("order-service", "catalog-service", "GET", "/svc/api/items/{}") in linked
        assert ("order-service", "catalog-service", "POST", "/svc/api/items") in linked

        queries = QueryService(store)
        impact = queries.impact_of_diff(
            repo="catalog-service",
            changed_files=[
                "src/main/java/com/example/catalog/CatalogController.java",
            ],
        )
        assert "error" not in impact
        impacted = {item["repo"] for item in impact["impacted_repos"]}
        assert "catalog-service" in impacted
        assert "order-service" in impacted
        order_impact = next(
            item for item in impact["impacted_repos"] if item["repo"] == "order-service"
        )
        assert "HTTP_CALLS" in order_impact["edge_types"]
        assert any("GET /svc/api/items" in boundary for boundary in order_impact["boundaries"])
    finally:
        store.close()
