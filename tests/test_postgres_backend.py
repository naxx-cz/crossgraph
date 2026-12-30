from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from crossgraph.config import load_config
from crossgraph.models import Edge, EdgeKind, Graph, Node, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import reindex_workspace, scan_workspace
from crossgraph.store import open_store

PG_URL = os.environ.get("CROSSGRAPH_TEST_DATABASE_URL")
MULTI = Path(__file__).parent / "fixtures" / "multi-repo"
INFRA = Path(__file__).parent / "fixtures" / "infra-multi-repo"
MIGRATION_LINK = Path(__file__).parent / "fixtures" / "sql-migration-link"

pytestmark = pytest.mark.skipif(not PG_URL, reason="PostgreSQL URL not configured")


def _reset_postgres(db_url: str) -> None:
    store = open_store(db_url)
    try:
        with store.engine.begin() as conn:
            conn.execute(
                text("DROP TABLE IF EXISTS edges, nodes, graph_meta, scan_repos, file_hashes CASCADE")
            )
    finally:
        store.close()


@pytest.fixture()
def pg_url() -> str:
    assert PG_URL is not None
    _reset_postgres(PG_URL)
    return PG_URL


def test_postgres_scan_search_and_blast_radius(pg_url: str) -> None:
    config = load_config(config_path=MULTI / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=pg_url)
    try:
        queries = QueryService(store)
        hits = queries.search_symbols("OrderController")
        assert any(item["name"] == "OrderController" for item in hits)
        blast = queries.blast_radius("orders")
        assert "order-service" in blast["affected_repos"]
        assert "inventory-service" in blast["affected_repos"]
        tables = {node.qualified_name for node in store.list_nodes(kind=NodeKind.DB_TABLE)}
        assert "orders" in tables
        assert store.list_edges(kind=EdgeKind.HTTP_CALLS)
        found = store.find_nodes_by_name("orders")
        assert any(node.kind == NodeKind.DB_TABLE for node in found)
        searched = store.search("inventory")
        assert searched
        repos = {item["name"] for item in queries.list_repos()}
        assert repos == {"frontend", "order-service", "inventory-service", "fulfillment"}
    finally:
        store.close()


def test_postgres_json_roundtrip_and_readonly(pg_url: str) -> None:
    graph = Graph()
    graph.add_node(
        Node(
            id="db_table:objednávky",
            kind=NodeKind.DB_TABLE,
            name="objednávky",
            qualified_name="objednávky",
            extra={"defined_in": "schema", "nested": {"ok": True}, "note": "příliš žluťoučký"},
        )
    )
    graph.add_node(
        Node(
            id="file:schema:V1.sql",
            kind=NodeKind.FILE,
            name="V1.sql",
            qualified_name="schema:V1.sql",
            repo="schema",
            path="V1.sql",
        )
    )
    graph.add_edge(
        Edge(
            src="file:schema:V1.sql",
            dst="db_table:objednávky",
            kind=EdgeKind.SQL_DEFINES,
            extra={"line": 1, "statement": "CREATE TABLE"},
            evidence=[{"path": "V1.sql", "line": 1}],
        )
    )
    store = open_store(pg_url)
    try:
        store.replace_graph(graph, meta={"backend": "postgres"})
        node = store.get_node("db_table:objednávky")
        assert node is not None
        assert node.extra["nested"]["ok"] is True
        assert node.extra["note"] == "příliš žluťoučký"
        edges = store.list_edges(kind=EdgeKind.SQL_DEFINES)
        assert edges[0].evidence[0]["line"] == 1
        assert store.meta()["backend"] == "postgres"
        hits = store.search("objednávky")
        assert any(item.id == "db_table:objednávky" for item in hits)
    finally:
        store.close()

    readonly = open_store(pg_url, readonly=True)
    try:
        assert readonly.get_node("db_table:objednávky") is not None
        with pytest.raises(RuntimeError, match="read-only"):
            readonly.replace_graph(Graph())
    finally:
        readonly.close()


def test_postgres_schema_upgrade_adds_evidence_columns(pg_url: str) -> None:
    store = open_store(pg_url)
    try:
        with store.engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS edges, nodes, graph_meta, scan_repos, file_hashes CASCADE"))
            conn.execute(
                text(
                    """
                    CREATE TABLE nodes (
                        id VARCHAR(512) PRIMARY KEY,
                        kind VARCHAR(64) NOT NULL,
                        name VARCHAR(512) NOT NULL,
                        qualified_name VARCHAR(1024) NOT NULL,
                        repo VARCHAR(256),
                        path VARCHAR(1024),
                        language VARCHAR(64),
                        symbol_kind VARCHAR(64),
                        start_line INTEGER,
                        end_line INTEGER,
                        extra JSON NOT NULL
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    CREATE TABLE edges (
                        id SERIAL PRIMARY KEY,
                        src VARCHAR(512) NOT NULL,
                        dst VARCHAR(512) NOT NULL,
                        kind VARCHAR(64) NOT NULL,
                        extra JSON NOT NULL
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    CREATE TABLE graph_meta (
                        key VARCHAR(128) PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
            )
            conn.execute(
                text(
                    "INSERT INTO nodes (id, kind, name, qualified_name, extra) "
                    "VALUES ('file:orders:OrderEvents.java', 'file', 'OrderEvents.java', "
                    "'orders:OrderEvents.java', '{}')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO nodes (id, kind, name, qualified_name, extra) "
                    "VALUES ('kafka_topic:order-events', 'kafka_topic', 'order-events', "
                    "'order-events', '{}')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO edges (src, dst, kind, extra) VALUES "
                    "('file:orders:OrderEvents.java', 'kafka_topic:order-events', "
                    "'KAFKA_PRODUCES', :extra)"
                ),
                {"extra": json.dumps({"line": 15})},
            )
    finally:
        store.close()

    upgraded = open_store(pg_url)
    try:
        columns = {column["name"] for column in inspect(upgraded.engine).get_columns("edges")}
        assert {"confidence", "rule", "evidence"} <= columns
        edges = upgraded.list_edges(kind=EdgeKind.KAFKA_PRODUCES)
        assert edges
        assert edges[0].rule == "kafka_topic_name"
        assert edges[0].confidence
        assert upgraded.meta().get("schema_version") == 2
    finally:
        upgraded.close()


def test_postgres_incremental_delete_and_hashes(pg_url: str, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    shutil.copytree(MULTI, workspace)
    config = load_config(config_path=workspace / "crossgraph.yaml")
    first = reindex_workspace(config=config, db_url=pg_url)
    first.store.close()

    source = workspace / "frontend" / "src" / "api" / "orders.ts"
    source.unlink()
    second = reindex_workspace(config=config, db_url=pg_url)
    try:
        assert second.stats.files_deleted >= 1
        remaining = [
            node
            for node in second.store.list_nodes(kind=NodeKind.HTTP_CLIENT_CALL)
            if node.repo == "frontend" and node.path == "src/api/orders.ts"
        ]
        assert remaining == []
        hashes = second.store.get_file_hashes("frontend")
        assert "src/api/orders.ts" not in hashes
        state = second.store.get_repo_scan_state("inventory-service")
        assert state is not None
    finally:
        second.store.close()


def test_postgres_infra_and_migration_fixtures(pg_url: str) -> None:
    infra = load_config(config_path=INFRA / "crossgraph.yaml")
    _graph, store = scan_workspace(config=infra, db_url=pg_url)
    try:
        blast = QueryService(store).blast_radius("orders")
        assert "order-service" in blast["affected_repos"]
        assert store.list_edges(kind=EdgeKind.SQL_DEFINES)
    finally:
        store.close()

    _reset_postgres(pg_url)
    linked = load_config(config_path=MIGRATION_LINK / "crossgraph.yaml")
    _graph, store = scan_workspace(config=linked, db_url=pg_url)
    try:
        blast = QueryService(store).blast_radius("users")
        assert "schema" in blast["affected_repos"]
        assert "billing" in blast["affected_repos"]
    finally:
        store.close()
