from __future__ import annotations

from pathlib import Path

from starlette.testclient import TestClient

from crossgraph.config import load_config
from crossgraph.http_auth import configure_config_tokens
from crossgraph.mcp_server import configure_runtime, create_http_app
from crossgraph.scanner import scan_workspace

FIXTURES = Path(__file__).parent / "fixtures" / "multi-repo"


def _prepare(tmp_path: Path, monkeypatch=None) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURES / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    store.close()
    configure_runtime(
        db_url=db_url,
        readonly=True,
        config=config,
        config_path=FIXTURES / "crossgraph.yaml",
        workspace=FIXTURES,
    )
    configure_config_tokens(config.api_tokens)
    if monkeypatch is not None:
        monkeypatch.delenv("CROSSGRAPH_API_TOKEN", raising=False)
        monkeypatch.delenv("CROSSGRAPH_API_TOKENS", raising=False)


def test_api_index_lists_read_only_endpoints(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        response = client.get("/api")
    assert response.status_code == 200
    payload = response.json()
    assert payload["read_only"] is True
    paths = {item["path"] for item in payload["endpoints"]}
    assert "/api/repos" in paths
    assert "/api/graph" in paths
    assert "/api/nodes/{id}" in paths
    assert "/api/blast-radius" in paths


def test_api_repos_include_scan_metadata_and_counts(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        response = client.get("/api/repos")
    assert response.status_code == 200
    payload = response.json()
    names = {item["name"] for item in payload["repos"]}
    assert names == {"frontend", "order-service", "inventory-service", "fulfillment"}
    order = next(item for item in payload["repos"] if item["name"] == "order-service")
    assert order["configured"] is True
    assert order["indexed"] is True
    assert order["file_count"] >= 1
    assert order["symbol_count"] >= 1
    assert order["node_count"] >= order["file_count"]
    assert order["edge_count"] >= 1
    assert order["last_scanned_at"]
    assert "java" in order["languages"]
    assert "http_endpoint" in order["boundary_kinds"]
    assert order["path"]


def test_api_repo_detail_lists_boundaries_and_cross_repo_links(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        response = client.get("/api/repos/order-service")
        missing = client.get("/api/repos/does-not-exist")
    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "order-service"
    kinds = {item["kind"] for item in payload["boundaries"]}
    assert "http_endpoint" in kinds
    linked = [item for item in payload["boundaries"] if item["cross_repo_links"]]
    assert linked
    assert payload["graph"]["level"] == "boundary"
    assert missing.status_code == 404


def test_api_graph_repo_level_and_drill_down(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        overview = client.get("/api/graph")
        drill = client.get("/api/graph", params={"repo": "frontend"})
        missing = client.get("/api/graph", params={"repo": "missing-repo"})
    assert overview.status_code == 200
    graph = overview.json()
    assert graph["level"] == "repo"
    repo_ids = {node["id"] for node in graph["nodes"]}
    assert "frontend" in repo_ids
    assert "order-service" in repo_ids
    pairs = {(edge["src"], edge["dst"]) for edge in graph["edges"]}
    assert ("frontend", "order-service") in pairs
    frontend_edge = next(
        edge for edge in graph["edges"] if edge["src"] == "frontend" and edge["dst"] == "order-service"
    )
    assert "HTTP" in frontend_edge["label"] or "HTTP_CALLS" in frontend_edge["kinds"]
    assert drill.status_code == 200
    drilled = drill.json()
    assert drilled["level"] == "boundary"
    assert drilled["repo"] == "frontend"
    assert any(node["kind"] == "http_client_call" for node in drilled["nodes"])
    assert all(node["kind"] not in {"file", "symbol", "repository"} for node in drilled["nodes"])
    assert missing.status_code == 404


def test_api_search_and_node_detail_include_edge_evidence(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        search = client.get("/api/search", params={"q": "order-events"})
        missing_query = client.get("/api/search")
        topic = client.get("/api/nodes/kafka_topic:order-events")
        endpoint = client.get("/api/nodes/http_endpoint:order-service:GET:/api/orders")
        missing_node = client.get("/api/nodes/does-not-exist")
    assert search.status_code == 200
    results = search.json()["results"]
    assert any(item["id"] == "kafka_topic:order-events" for item in results)
    assert missing_query.status_code == 400
    assert topic.status_code == 200
    detail = topic.json()
    assert detail["node"]["id"] == "kafka_topic:order-events"
    edges = detail["incoming"] + detail["outgoing"]
    assert edges
    evidenced = [edge for edge in edges if edge.get("confidence") is not None]
    assert evidenced
    assert any(edge.get("evidence") for edge in evidenced)
    assert endpoint.status_code == 200
    assert endpoint.json()["node"]["kind"] == "http_endpoint"
    assert missing_node.status_code == 404


def test_api_blast_radius_json_mermaid_and_html(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        json_response = client.get("/api/blast-radius", params={"id": "order-events"})
        mermaid = client.get("/api/blast-radius", params={"id": "order-events", "format": "mermaid"})
        html = client.get("/api/blast-radius", params={"id": "order-events", "format": "html"})
        missing = client.get("/api/blast-radius")
        unknown = client.get("/api/blast-radius", params={"id": "no-such-node"})
    assert json_response.status_code == 200
    payload = json_response.json()
    assert "inventory-service" in payload["affected_repos"] or "fulfillment" in payload["affected_repos"]
    assert mermaid.status_code == 200
    assert mermaid.json()["format"] == "mermaid"
    assert "flowchart" in mermaid.json()["mermaid"]
    assert html.status_code == 200
    assert "text/html" in html.headers["content-type"]
    assert "<html" in html.text.lower()
    assert missing.status_code == 400
    assert unknown.status_code == 404


def test_api_requires_bearer_when_token_configured(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path)
    monkeypatch.setenv("CROSSGRAPH_API_TOKEN", "api-secret")
    with TestClient(create_http_app()) as client:
        denied = client.get("/api/repos")
        health = client.get("/health")
        allowed = client.get("/api/repos", headers={"Authorization": "Bearer api-secret"})
        graph = client.get("/api/graph", headers={"Authorization": "Bearer api-secret"})
    assert denied.status_code == 401
    assert denied.headers["www-authenticate"] == "Bearer"
    assert health.status_code == 200
    assert allowed.status_code == 200
    assert graph.status_code == 200


def test_api_rejects_mutating_methods(tmp_path: Path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    with TestClient(create_http_app()) as client:
        posted = client.post("/api/repos", json={"name": "injected"})
        deleted = client.delete("/api/nodes/kafka_topic:order-events")
    assert posted.status_code in {404, 405, 401}
    assert deleted.status_code in {404, 405, 401}
