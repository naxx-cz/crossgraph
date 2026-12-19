from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.extract.base import FileContext
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures"
JVM = FIXTURES / "jvm"
MULTI = FIXTURES / "jvm-multi-repo"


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


def _endpoints(path: Path, repo_root: Path | None = None) -> set[tuple[str, str]]:
    extraction = extract_file(_ctx(path, repo_root=repo_root))
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_ENDPOINT
    }


def _clients(path: Path, repo_root: Path | None = None) -> set[tuple[str, str]]:
    extraction = extract_file(_ctx(path, repo_root=repo_root))
    return {
        (str(node.extra.get("method")), str(node.extra.get("path")))
        for node in extraction.nodes
        if node.kind == NodeKind.HTTP_CLIENT_CALL
    }


def test_micronaut_http_messaging_and_sql() -> None:
    endpoints = _endpoints(JVM / "micronaut/OrderController.java", JVM / "micronaut")
    assert ("GET", "/mn/orders") in endpoints
    assert ("GET", "/mn/orders/{}") in endpoints
    assert ("POST", "/mn/orders") in endpoints
    assert ("GET", "/mn/orders/search") in endpoints
    clients = _clients(JVM / "micronaut/InventoryClient.java", JVM / "micronaut")
    assert ("GET", "/mn/inventory/{}") in clients
    messaging = extract_file(_ctx(JVM / "micronaut/OrderMessaging.java", JVM / "micronaut"))
    assert any(node.kind == NodeKind.KAFKA_TOPIC and node.name == "mn-orders" for node in messaging.nodes)
    assert any(edge.kind == EdgeKind.KAFKA_PRODUCES for edge in messaging.edges)
    assert any(edge.kind == EdgeKind.KAFKA_CONSUMES for edge in messaging.edges)
    assert any(node.kind == NodeKind.RABBITMQ_QUEUE and node.name == "mn-notify" for node in messaging.nodes)
    entity = extract_file(_ctx(JVM / "micronaut/OrderEntity.java", JVM / "micronaut"))
    tables = {node.qualified_name for node in entity.nodes if node.kind == NodeKind.DB_TABLE}
    assert "mn_orders" in tables
    assert any(edge.kind == EdgeKind.SQL_READS for edge in entity.edges)
    kotlin = _endpoints(JVM / "kotlin/MicronautOrders.kt", JVM / "kotlin")
    assert ("GET", "/mn/kotlin-orders/open") in kotlin


def test_quarkus_jaxrs_smallrye_and_panache() -> None:
    root = JVM / "quarkus"
    endpoints = _endpoints(root / "InvoiceResource.java", root)
    assert ("GET", "/qx/invoices") in endpoints
    assert ("GET", "/qx/invoices/{}") in endpoints
    assert ("POST", "/qx/invoices") in endpoints
    clients = _clients(root / "InvoiceClient.java", root)
    assert ("GET", "/qx/invoices") in clients
    messaging = extract_file(_ctx(root / "InvoiceMessaging.java", root))
    topics = {node.name for node in messaging.nodes if node.kind == NodeKind.KAFKA_TOPIC}
    queues = {node.name for node in messaging.nodes if node.kind == NodeKind.RABBITMQ_QUEUE}
    assert "mn-orders" in topics
    assert "qx-invoices" in topics
    assert "mn-notify" in queues
    entity = extract_file(_ctx(root / "InvoiceEntity.java", root))
    tables = {node.qualified_name for node in entity.nodes if node.kind == NodeKind.DB_TABLE}
    assert "qx_invoices" in tables


def test_helidon_mp_and_se() -> None:
    mp_root = JVM / "helidon-mp"
    assert ("GET", "/hmp/notify") in _endpoints(mp_root / "NotifyResource.java", mp_root)
    assert ("GET", "/qx/invoices") in _clients(mp_root / "InvoiceRestClient.java", mp_root)
    messaging = extract_file(_ctx(mp_root / "NotifyMessaging.java", mp_root))
    assert any(node.name == "qx-invoices" for node in messaging.nodes if node.kind == NodeKind.KAFKA_TOPIC)
    se = JVM / "helidon-se/AdminServer.java"
    endpoints = _endpoints(se, JVM / "helidon-se")
    assert ("GET", "/hse/admin") in endpoints
    assert ("POST", "/hse/admin") in endpoints
    assert ("PUT", "/hse/items/{}") in endpoints
    clients = _clients(se, JVM / "helidon-se")
    assert ("GET", "/qx/invoices") in clients
    sql = extract_file(_ctx(se, JVM / "helidon-se"))
    assert any(edge.kind == EdgeKind.SQL_READS for edge in sql.edges)
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in sql.edges)


def test_ktor_vertx_javalin() -> None:
    ktor = JVM / "ktor/Application.kt"
    endpoints = _endpoints(ktor, JVM / "ktor")
    assert ("GET", "/ktor/orders") in endpoints
    assert ("POST", "/ktor/orders") in endpoints
    assert ("GET", "/ktor/admin/health") in endpoints
    clients = _clients(ktor, JVM / "ktor")
    assert ("GET", "/mn/orders") in clients
    vertx = _endpoints(JVM / "vertx/EdgeVerticle.java", JVM / "vertx")
    assert ("GET", "/vertx/edge") in vertx
    assert ("PUT", "/vertx/edge/{}") in vertx
    vertx_clients = _clients(JVM / "vertx/EdgeVerticle.java", JVM / "vertx")
    assert ("GET", "/mn/orders") in vertx_clients
    javalin = _endpoints(JVM / "javalin/OpsApp.java", JVM / "javalin")
    assert ("GET", "/javalin/ops") in javalin
    assert ("DELETE", "/javalin/ops/{}") in javalin


def test_jvm_sql_query_mybatis_jdbc() -> None:
    report = extract_file(_ctx(JVM / "sql/ReportRepository.java", JVM / "sql"))
    mapper = extract_file(_ctx(JVM / "sql/InvoiceMapper.java", JVM / "sql"))
    tables = {
        node.qualified_name
        for node in (*report.nodes, *mapper.nodes)
        if node.kind == NodeKind.DB_TABLE
    }
    assert "qx_invoices" in tables
    assert any(edge.kind == EdgeKind.SQL_READS for edge in report.edges)
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in report.edges)
    assert any(edge.kind == EdgeKind.SQL_READS for edge in mapper.edges)
    assert any(edge.kind == EdgeKind.SQL_WRITES for edge in mapper.edges)


def test_spring_regression_still_extracts() -> None:
    endpoints = _endpoints(
        FIXTURES / "multi-repo/order-service/src/main/java/com/example/orders/OrderController.java",
        FIXTURES / "multi-repo/order-service",
    )
    assert ("GET", "/api/orders") in endpoints
    assert ("POST", "/api/orders") in endpoints


def test_jvm_cross_repo_resolution(tmp_path: Path) -> None:
    config = load_config(config_path=MULTI / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=f"sqlite:///{tmp_path / 'jvm.db'}")
    try:
        http_edges = store.list_edges(kind=EdgeKind.HTTP_CALLS)
        assert http_edges
        linked_paths = {
            store.get_node(edge.dst).extra.get("path")
            for edge in http_edges
            if store.get_node(edge.dst) is not None
        }
        assert "/mn/orders" in linked_paths
        assert "/qx/invoices" in linked_paths
        topics = {node.name for node in store.list_nodes(kind=NodeKind.KAFKA_TOPIC)}
        assert "mn-orders" in topics
        assert "qx-invoices" in topics
        queries = QueryService(store)
        kafka_trace = queries.trace_cross_repo("mn-orders")
        assert "micronaut-orders" in kafka_trace["repos"]
        assert "quarkus-billing" in kafka_trace["repos"]
        blast = queries.blast_radius("qx_invoices")
        assert "jdbc-reports" in blast["affected_repos"]
        assert "helidon-se-admin" in blast["affected_repos"] or "quarkus-billing" in blast["affected_repos"]
        frameworks = {
            node.extra.get("framework")
            for node in store.list_nodes(kind=NodeKind.HTTP_ENDPOINT)
        }
        assert {"micronaut", "jaxrs", "helidon-mp", "helidon-se", "ktor", "vertx", "javalin"} <= frameworks
    finally:
        store.close()
