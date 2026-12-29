from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind
from crossgraph.query import QueryService
from crossgraph.query.compact import format_symbol_context, format_trace
from crossgraph.scanner import scan_workspace
from crossgraph.store import open_store

FIXTURE = Path(__file__).parent / "fixtures" / "multi-repo"


def test_http_and_kafka_edges_persist_confidence_rule_and_evidence(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        http_edges = [
            edge
            for edge in store.list_edges(kind=EdgeKind.HTTP_CALLS)
            if edge.extra.get("client_repo") == "frontend" and edge.extra.get("server_repo") == "order-service"
        ]
        assert http_edges
        edge = next(item for item in http_edges if item.extra.get("path") == "/api/orders")
        assert edge.rule and edge.rule.startswith("http_method_path_")
        assert edge.confidence is not None and edge.confidence >= 0.68
        paths = {site.get("path") for site in edge.evidence if site.get("path")}
        assert any(path and path.endswith("orders.ts") for path in paths)
        assert any(path and path.endswith("OrderController.java") for path in paths)

        produces = store.list_edges(kind=EdgeKind.KAFKA_PRODUCES)
        assert produces
        kafka = produces[0]
        assert kafka.rule == "kafka_topic_name"
        assert kafka.confidence and kafka.confidence >= 0.9
        assert any(site.get("path", "").endswith("OrderEvents.java") for site in kafka.evidence)
        store.close()

        reopened = open_store(db_url, readonly=True)
        try:
            persisted = [
                item
                for item in reopened.list_edges(kind=EdgeKind.HTTP_CALLS)
                if item.extra.get("path") == "/api/orders" and item.rule
            ]
            assert persisted
            assert persisted[0].evidence
        finally:
            reopened.close()
    finally:
        store.close()


def test_mcp_compact_evidence_is_summarized_until_requested(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        queries = QueryService(store)
        raw = queries.trace_cross_repo("order-events")
        compact = format_trace(raw, token_budget=32_000)
        detailed = format_trace(raw, token_budget=32_000, include_evidence=True)
        kafka_edges = [edge for edge in compact["edges"] if str(edge.get("kind", "")).startswith("KAFKA_")]
        assert kafka_edges
        assert isinstance(kafka_edges[0]["evidence"], str)
        assert ":" in kafka_edges[0]["evidence"]
        assert kafka_edges[0]["rule"] == "kafka_topic_name"
        detailed_kafka = [edge for edge in detailed["edges"] if str(edge.get("kind", "")).startswith("KAFKA_")]
        assert isinstance(detailed_kafka[0]["evidence"], list)
        assert any(site.get("path") for site in detailed_kafka[0]["evidence"])

        context = format_symbol_context(queries.get_symbol_context("POST /api/orders"), token_budget=32_000)
        http_edges = [
            edge
            for edge in (*(context.get("incoming") or []), *(context.get("outgoing") or []))
            if edge.get("kind") == "HTTP_CALLS"
        ]
        assert http_edges
        assert http_edges[0].get("confidence")
        cli = queries.get_symbol_context("POST /api/orders")
        cli_http = [edge for edge in cli["incoming"] if edge["kind"] == "HTTP_CALLS"]
        assert cli_http
        assert isinstance(cli_http[0]["evidence"], list)
    finally:
        store.close()
