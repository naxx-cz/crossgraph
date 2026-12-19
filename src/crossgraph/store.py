"""SQLAlchemy persistence for SQLite (default) and PostgreSQL."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    event,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from crossgraph.models import Edge, EdgeKind, Graph, Node, NodeKind

metadata = MetaData()

nodes_table = Table(
    "nodes",
    metadata,
    Column("id", String(512), primary_key=True),
    Column("kind", String(64), nullable=False),
    Column("name", String(512), nullable=False),
    Column("qualified_name", String(1024), nullable=False),
    Column("repo", String(256)),
    Column("path", String(1024)),
    Column("language", String(64)),
    Column("symbol_kind", String(64)),
    Column("start_line", Integer),
    Column("end_line", Integer),
    Column("extra", JSON, nullable=False, default=dict),
    Index("ix_nodes_kind", "kind"),
    Index("ix_nodes_name", "name"),
    Index("ix_nodes_repo", "repo"),
    Index("ix_nodes_qualified_name", "qualified_name"),
)

edges_table = Table(
    "edges",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("src", String(512), nullable=False),
    Column("dst", String(512), nullable=False),
    Column("kind", String(64), nullable=False),
    Column("extra", JSON, nullable=False, default=dict),
    Index("ix_edges_src", "src"),
    Index("ix_edges_dst", "dst"),
    Index("ix_edges_kind", "kind"),
)

meta_table = Table(
    "graph_meta",
    metadata,
    Column("key", String(128), primary_key=True),
    Column("value", Text, nullable=False),
)


class GraphStore:
    """Read/write access to the persisted CrossGraph."""

    def __init__(self, db_url: str, *, readonly: bool = False) -> None:
        self.db_url = db_url
        self.readonly = readonly
        connect_args: dict[str, Any] = {}
        if db_url.startswith("sqlite:"):
            connect_args["check_same_thread"] = False
            if "immutable=1" in db_url or "mode=ro" in db_url:
                connect_args["uri"] = True
        self.engine: Engine = create_engine(db_url, future=True, connect_args=connect_args)
        if db_url.startswith("sqlite:") and not readonly:
            self._configure_sqlite()
        if not readonly:
            self._ensure_parent_dir()
            metadata.create_all(self.engine)
            self._ensure_search_index()

    def _ensure_parent_dir(self) -> None:
        if not self.db_url.startswith("sqlite:///"):
            return
        raw = self.db_url.removeprefix("sqlite:///")
        if raw.startswith("file:"):
            return
        path = Path(raw)
        path.parent.mkdir(parents=True, exist_ok=True)

    def _configure_sqlite(self) -> None:
        @event.listens_for(self.engine, "connect")
        def _set_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    def _ensure_search_index(self) -> None:
        if not self.db_url.startswith("sqlite:"):
            return
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS node_fts USING fts5(
                        node_id UNINDEXED,
                        name,
                        qualified_name,
                        path,
                        extra
                    )
                    """
                )
            )

    def replace_graph(self, graph: Graph, *, meta: dict[str, Any] | None = None) -> None:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            conn.execute(delete(edges_table))
            conn.execute(delete(nodes_table))
            conn.execute(delete(meta_table))
            if graph.nodes:
                conn.execute(
                    nodes_table.insert(),
                    [_node_row(node) for node in graph.nodes.values()],
                )
            persisted_edges = [
                edge
                for edge in graph.edges.values()
                if not (edge.src == edge.dst and edge.extra.get("unresolved"))
            ]
            if persisted_edges:
                conn.execute(
                    edges_table.insert(),
                    [_edge_row(edge) for edge in persisted_edges],
                )
            payload = meta or {}
            payload.setdefault("node_count", len(graph.nodes))
            payload.setdefault("edge_count", len(graph.edges))
            conn.execute(
                meta_table.insert(),
                [{"key": key, "value": json.dumps(value)} for key, value in payload.items()],
            )
            if self.db_url.startswith("sqlite:"):
                conn.execute(text("DELETE FROM node_fts"))
                if graph.nodes:
                    conn.execute(
                        text(
                            """
                            INSERT INTO node_fts (node_id, name, qualified_name, path, extra)
                            VALUES (:node_id, :name, :qualified_name, :path, :extra)
                            """
                        ),
                        [
                            {
                                "node_id": node.id,
                                "name": node.name,
                                "qualified_name": node.qualified_name,
                                "path": node.path or "",
                                "extra": json.dumps(node.extra),
                            }
                            for node in graph.nodes.values()
                        ],
                    )

    def get_node(self, node_id: str) -> Node | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(nodes_table).where(nodes_table.c.id == node_id)).mappings().first()
        return _row_to_node(row) if row else None

    def list_nodes(
        self,
        *,
        kind: str | None = None,
        repo: str | None = None,
        limit: int | None = None,
    ) -> list[Node]:
        stmt = select(nodes_table)
        if kind:
            stmt = stmt.where(nodes_table.c.kind == kind)
        if repo:
            stmt = stmt.where(nodes_table.c.repo == repo)
        stmt = stmt.order_by(nodes_table.c.kind, nodes_table.c.qualified_name)
        if limit is not None:
            stmt = stmt.limit(limit)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [_row_to_node(row) for row in rows]

    def list_edges(
        self,
        *,
        src: str | None = None,
        dst: str | None = None,
        kind: str | None = None,
    ) -> list[Edge]:
        stmt = select(edges_table)
        if src:
            stmt = stmt.where(edges_table.c.src == src)
        if dst:
            stmt = stmt.where(edges_table.c.dst == dst)
        if kind:
            stmt = stmt.where(edges_table.c.kind == kind)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [_row_to_edge(row) for row in rows]

    def neighbors(self, node_id: str) -> tuple[list[Edge], list[Edge]]:
        outgoing = self.list_edges(src=node_id)
        incoming = self.list_edges(dst=node_id)
        return outgoing, incoming

    def search(self, query: str, *, kind: str | None = None, limit: int = 25) -> list[Node]:
        query = query.strip()
        if not query:
            return []
        if self.db_url.startswith("sqlite:"):
            return self._search_sqlite(query, kind=kind, limit=limit)
        return self._search_sql(query, kind=kind, limit=limit)

    def _search_sqlite(self, query: str, *, kind: str | None, limit: int) -> list[Node]:
        fts_query = _fts_query(query)
        sql = """
            SELECT n.*
            FROM node_fts
            JOIN nodes n ON n.id = node_fts.node_id
            WHERE node_fts MATCH :query
        """
        params: dict[str, Any] = {"query": fts_query, "limit": limit}
        if kind:
            sql += " AND n.kind = :kind"
            params["kind"] = kind
        sql += " LIMIT :limit"
        try:
            with self.engine.connect() as conn:
                rows = conn.execute(text(sql), params).mappings().all()
            if rows:
                return [_row_to_node(row) for row in rows]
        except SQLAlchemyError:
            pass
        return self._search_sql(query, kind=kind, limit=limit)

    def _search_sql(self, query: str, *, kind: str | None, limit: int) -> list[Node]:
        pattern = f"%{query}%"
        stmt = select(nodes_table).where(
            nodes_table.c.name.ilike(pattern)
            | nodes_table.c.qualified_name.ilike(pattern)
            | nodes_table.c.path.ilike(pattern)
            | nodes_table.c.id.ilike(pattern)
        )
        if kind:
            stmt = stmt.where(nodes_table.c.kind == kind)
        stmt = stmt.limit(limit)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [_row_to_node(row) for row in rows]

    def find_nodes_by_name(self, name: str, *, kind: str | None = None) -> list[Node]:
        stmt = select(nodes_table).where(
            (nodes_table.c.id == name)
            | (nodes_table.c.name == name)
            | (nodes_table.c.qualified_name == name)
        )
        if kind:
            stmt = stmt.where(nodes_table.c.kind == kind)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        if rows:
            return [_row_to_node(row) for row in rows]
        return self.search(name, kind=kind, limit=10)

    def meta(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            try:
                rows = conn.execute(select(meta_table)).mappings().all()
            except SQLAlchemyError:
                return {}
        result: dict[str, Any] = {}
        for row in rows:
            try:
                result[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                result[row["key"]] = row["value"]
        return result

    def close(self) -> None:
        self.engine.dispose()


def open_store(db_url: str, *, readonly: bool = False) -> GraphStore:
    return GraphStore(db_url, readonly=readonly)


def _node_row(node: Node) -> dict[str, Any]:
    return {
        "id": node.id,
        "kind": str(node.kind),
        "name": node.name,
        "qualified_name": node.qualified_name,
        "repo": node.repo,
        "path": node.path,
        "language": node.language,
        "symbol_kind": node.symbol_kind,
        "start_line": node.start_line,
        "end_line": node.end_line,
        "extra": node.extra or {},
    }


def _edge_row(edge: Edge) -> dict[str, Any]:
    return {"src": edge.src, "dst": edge.dst, "kind": str(edge.kind), "extra": edge.extra or {}}


def _row_to_node(row: Any) -> Node:
    extra = row["extra"] or {}
    if isinstance(extra, str):
        extra = json.loads(extra)
    return Node(
        id=row["id"],
        kind=NodeKind(row["kind"]),
        name=row["name"],
        qualified_name=row["qualified_name"],
        repo=row["repo"],
        path=row["path"],
        language=row["language"],
        symbol_kind=row["symbol_kind"],
        start_line=row["start_line"],
        end_line=row["end_line"],
        extra=extra,
    )


def _row_to_edge(row: Any) -> Edge:
    extra = row["extra"] or {}
    if isinstance(extra, str):
        extra = json.loads(extra)
    return Edge(src=row["src"], dst=row["dst"], kind=EdgeKind(row["kind"]), extra=extra)


def _fts_query(query: str) -> str:
    tokens = [token for token in query.replace('"', " ").split() if token]
    if not tokens:
        return query
    return " ".join(f'"{token}"*' for token in tokens)


def load_graph(store: GraphStore) -> Graph:
    graph = Graph()
    for node in store.list_nodes():
        graph.add_node(node)
    for edge in store.list_edges():
        graph.edges[edge.key] = edge
    return graph


def iter_kind(nodes: Iterable[Node], kind: NodeKind) -> list[Node]:
    return [node for node in nodes if node.kind == kind]
