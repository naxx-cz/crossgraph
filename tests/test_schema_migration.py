from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from sqlalchemy import inspect

from crossgraph.models import EdgeKind
from crossgraph.store import open_store


def test_opening_legacy_sqlite_adds_edge_evidence_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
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
        );
        CREATE TABLE edges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            src VARCHAR(512) NOT NULL,
            dst VARCHAR(512) NOT NULL,
            kind VARCHAR(64) NOT NULL,
            extra JSON NOT NULL
        );
        CREATE TABLE graph_meta (
            key VARCHAR(128) PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    conn.execute(
        "INSERT INTO nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "file:orders:OrderEvents.java",
            "file",
            "OrderEvents.java",
            "orders:OrderEvents.java",
            "orders",
            "OrderEvents.java",
            "java",
            None,
            1,
            10,
            json.dumps({}),
        ),
    )
    conn.execute(
        "INSERT INTO nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "kafka_topic:order-events",
            "kafka_topic",
            "order-events",
            "order-events",
            None,
            None,
            None,
            None,
            None,
            None,
            json.dumps({"topic": "order-events"}),
        ),
    )
    conn.execute(
        "INSERT INTO edges (src, dst, kind, extra) VALUES (?, ?, ?, ?)",
        (
            "file:orders:OrderEvents.java",
            "kafka_topic:order-events",
            "KAFKA_PRODUCES",
            json.dumps({"line": 15}),
        ),
    )
    conn.commit()
    conn.close()

    store = open_store(f"sqlite:///{db_path}")
    try:
        columns = {column["name"] for column in inspect(store.engine).get_columns("edges")}
        assert {"confidence", "rule", "evidence"} <= columns
        edges = store.list_edges(kind=EdgeKind.KAFKA_PRODUCES)
        assert edges
        assert edges[0].rule == "kafka_topic_name"
        assert edges[0].confidence
        assert any(site.get("path") == "OrderEvents.java" for site in edges[0].evidence)
        assert store.meta().get("schema_version") == 2
    finally:
        store.close()
