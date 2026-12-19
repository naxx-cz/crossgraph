from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.infra import extract_infra
from crossgraph.extract.languages import language_for_path
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "infra-multi-repo"


def _ctx(path: Path, repo: str = "infra") -> FileContext:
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


def test_kubernetes_deployment_service_and_ingress() -> None:
    deployment = extract_infra(_ctx(FIXTURES / "order-service/k8s/deployment.yaml", "order-service"))
    services = {node.name for node in deployment.nodes if node.kind == NodeKind.K8S_SERVICE}
    assert "order-service" in services
    assert "inventory-service" in services
    assert any(edge.kind == EdgeKind.DEPENDS_ON for edge in deployment.edges)
    topics = {node.name for node in deployment.nodes if node.kind == NodeKind.KAFKA_TOPIC}
    assert "order-events" in topics
    config = next(node.extra.get("config") for node in deployment.nodes if node.extra.get("config"))
    assert config["INVENTORY_URL"].startswith("http://inventory-service")

    service = extract_infra(_ctx(FIXTURES / "order-service/k8s/service.yaml", "order-service"))
    assert any(node.kind == NodeKind.K8S_SERVICE and node.name == "order-service" for node in service.nodes)

    ingress = extract_infra(_ctx(FIXTURES / "order-service/k8s/ingress.yaml", "order-service"))
    ingress_node = next(node for node in ingress.nodes if node.extra.get("ingress_paths"))
    assert ("/api/orders", "order-service") in [tuple(item) for item in ingress_node.extra["ingress_paths"]]


def test_helm_values_and_chart() -> None:
    values = extract_infra(_ctx(FIXTURES / "order-service/helm/values.yaml", "order-service"))
    assert any(node.kind == NodeKind.INFRA_SERVICE for node in values.nodes)
    config_nodes = [node for node in values.nodes if node.extra.get("config")]
    assert config_nodes
    flat = config_nodes[0].extra["config"]
    assert any("inventory-service" in str(value) for value in flat.values())
    chart = extract_infra(_ctx(FIXTURES / "order-service/helm/Chart.yaml", "order-service"))
    assert any(node.name == "order-service" for node in chart.nodes if node.kind == NodeKind.INFRA_SERVICE)


def test_docker_compose_env_and_depends_on() -> None:
    extraction = extract_infra(_ctx(FIXTURES / "gateway/docker-compose.yml", "gateway"))
    names = {node.name for node in extraction.nodes if node.kind == NodeKind.INFRA_SERVICE}
    assert {"gateway", "order-service", "inventory-service"} <= names
    assert any(edge.kind == EdgeKind.DEPENDS_ON for edge in extraction.edges)
    gateway = next(node for node in extraction.nodes if node.name == "gateway" and node.extra.get("config"))
    assert gateway.extra["config"]["ORDER_SERVICE_URL"] == "http://order-service:8080"
    assert gateway.extra["config"]["INVENTORY_URL"] == "http://inventory-service:8081"


def test_env_var_http_clients() -> None:
    extraction = extract_infra(_ctx(FIXTURES / "gateway/src/client.ts", "gateway"))
    clients = [node for node in extraction.nodes if node.kind == NodeKind.HTTP_CLIENT_CALL]
    keys = {node.extra.get("config_key") for node in clients}
    assert "ORDER_SERVICE_URL" in keys
    assert "INVENTORY_URL" in keys
    paths = {node.extra.get("path") for node in clients}
    assert "/api/health" in paths or any(str(path).endswith("/api/health") for path in paths)


def test_properties_service_urls() -> None:
    extraction = extract_infra(
        _ctx(FIXTURES / "inventory-service/src/main/resources/application.properties", "inventory-service")
    )
    config_nodes = [node for node in extraction.nodes if node.extra.get("config")]
    assert config_nodes
    assert config_nodes[0].extra["config"]["ORDER_SERVICE_URL"] == "http://order-service:8080"
    assert any(node.name == "order-service" for node in extraction.nodes)
