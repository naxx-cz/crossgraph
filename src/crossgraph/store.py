"""SQLAlchemy persistence for SQLite (default) and PostgreSQL."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    event,
    inspect,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from crossgraph.evidence import SCHEMA_VERSION, annotate_edge
from crossgraph.models import SHARED_BOUNDARY_KINDS, Edge, EdgeKind, Graph, Node, NodeKind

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
    Column("confidence", Float),
    Column("rule", String(128)),
    Column("evidence", JSON, nullable=False, default=list),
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

scan_repos_table = Table(
    "scan_repos",
    metadata,
    Column("repo_name", String(256), primary_key=True),
    Column("repo_path", String(1024)),
    Column("last_commit_sha", String(64)),
    Column("last_scanned_at", String(64)),
)

file_hashes_table = Table(
    "file_hashes",
    metadata,
    Column("repo_name", String(256), primary_key=True),
    Column("file_path", String(1024), primary_key=True),
    Column("content_sha256", String(64), nullable=False),
    Column("mtime", Float),
    Index("ix_file_hashes_repo", "repo_name"),
)

LINKER_EDGE_KINDS = frozenset(
    {
        EdgeKind.HTTP_CALLS,
        EdgeKind.BPMN_DELEGATES_TO,
    }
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
        self._legacy_edge_schema = False
        if not readonly:
            self._ensure_parent_dir()
            metadata.create_all(self.engine)
            self._migrate_schema()
            self._ensure_search_index()
        else:
            self._legacy_edge_schema = not self._edges_have_evidence_columns()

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

    def _edges_have_evidence_columns(self) -> bool:
        try:
            columns = {column["name"] for column in inspect(self.engine).get_columns("edges")}
        except SQLAlchemyError:
            return True
        return {"confidence", "rule", "evidence"} <= columns

    def _migrate_schema(self) -> None:
        """Add edge confidence/evidence columns to databases created before schema v2."""
        try:
            columns = {column["name"] for column in inspect(self.engine).get_columns("edges")}
        except SQLAlchemyError:
            return
        statements: list[str] = []
        if "confidence" not in columns:
            statements.append("ALTER TABLE edges ADD COLUMN confidence FLOAT")
        if "rule" not in columns:
            statements.append("ALTER TABLE edges ADD COLUMN rule VARCHAR(128)")
        if "evidence" not in columns:
            statements.append("ALTER TABLE edges ADD COLUMN evidence JSON")
        if statements:
            with self.engine.begin() as conn:
                for statement in statements:
                    conn.execute(text(statement))
                conn.execute(text("UPDATE edges SET evidence = '[]' WHERE evidence IS NULL"))
        with self.engine.begin() as conn:
            conn.execute(delete(meta_table).where(meta_table.c.key == "schema_version"))
            conn.execute(
                meta_table.insert(),
                {"key": "schema_version", "value": json.dumps(SCHEMA_VERSION)},
            )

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
        from crossgraph.evidence import annotate_graph

        annotate_graph(graph)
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
            payload.setdefault("schema_version", SCHEMA_VERSION)
            conn.execute(
                meta_table.insert(),
                [{"key": key, "value": json.dumps(value)} for key, value in payload.items()],
            )
            if self.db_url.startswith("sqlite:"):
                conn.execute(text("DELETE FROM node_fts"))
                self._insert_fts(conn, graph.nodes.values())

    def upsert_graph(self, graph: Graph) -> None:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        if not graph.nodes and not graph.edges:
            return
        from crossgraph.evidence import annotate_graph

        annotate_graph(graph)
        with self.engine.begin() as conn:
            persisted_nodes: list[Node] = []
            for node in graph.nodes.values():
                existing = (
                    conn.execute(select(nodes_table).where(nodes_table.c.id == node.id)).mappings().first()
                )
                merged = _merge_node(_row_to_node(existing), node) if existing else node
                persisted_nodes.append(merged)
                if existing:
                    conn.execute(
                        nodes_table.update()
                        .where(nodes_table.c.id == node.id)
                        .values(**_node_row(merged))
                    )
                else:
                    conn.execute(nodes_table.insert(), _node_row(merged))
            if self.db_url.startswith("sqlite:") and persisted_nodes:
                for node in persisted_nodes:
                    conn.execute(
                        text("DELETE FROM node_fts WHERE node_id = :node_id"),
                        {"node_id": node.id},
                    )
                self._insert_fts(conn, persisted_nodes)
            persisted_edges = [
                edge
                for edge in graph.edges.values()
                if not (edge.src == edge.dst and edge.extra.get("unresolved"))
            ]
            if persisted_edges:
                conn.execute(edges_table.insert(), [_edge_row(edge) for edge in persisted_edges])

    def delete_file_owned(self, repo_name: str, file_path: str) -> int:
        """Delete nodes and incident edges owned by one repository file."""
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        shared = {str(kind) for kind in SHARED_BOUNDARY_KINDS}
        with self.engine.begin() as conn:
            rows = conn.execute(
                select(nodes_table.c.id, nodes_table.c.kind).where(
                    nodes_table.c.repo == repo_name,
                    nodes_table.c.path == file_path,
                )
            ).all()
            node_ids = [
                row.id
                for row in rows
                if row.kind not in shared and row.kind != str(NodeKind.REPOSITORY)
            ]
            deleted = self._delete_nodes(conn, node_ids)
            self._gc_orphan_shared(conn)
            return deleted

    def delete_repo_owned(self, repo_name: str) -> int:
        """Delete file-local nodes for a repository without wiping other repos."""
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        shared = {str(kind) for kind in SHARED_BOUNDARY_KINDS}
        with self.engine.begin() as conn:
            rows = conn.execute(
                select(nodes_table.c.id, nodes_table.c.kind).where(nodes_table.c.repo == repo_name)
            ).all()
            node_ids = [row.id for row in rows if row.kind not in shared]
            deleted = self._delete_nodes(conn, node_ids)
            self._gc_orphan_shared(conn)
            conn.execute(delete(file_hashes_table).where(file_hashes_table.c.repo_name == repo_name))
            conn.execute(delete(scan_repos_table).where(scan_repos_table.c.repo_name == repo_name))
            return deleted

    def delete_scip_for_repo(self, repo_name: str) -> int:
        """Remove one repository's SCIP edges without wiping Tree-sitter data."""
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        scip_kinds = {
            str(EdgeKind.SCIP_DEFINES),
            str(EdgeKind.SCIP_REFERENCES),
            str(EdgeKind.SCIP_IMPLEMENTS),
            str(EdgeKind.DEFINES),
        }
        with self.engine.begin() as conn:
            rows = conn.execute(select(edges_table)).mappings().all()
            edge_ids: list[int] = []
            for row in rows:
                extra = row["extra"] or {}
                if isinstance(extra, str):
                    extra = json.loads(extra)
                kind = str(row["kind"])
                if kind not in scip_kinds:
                    continue
                if extra.get("source") != "scip":
                    continue
                owner = extra.get("repo") or extra.get("source_repo")
                if owner == repo_name:
                    edge_ids.append(row["id"])
            if edge_ids:
                conn.execute(delete(edges_table).where(edges_table.c.id.in_(edge_ids)))
            self._gc_orphan_shared(conn)
            return len(edge_ids)

    def delete_linker_edges(self) -> int:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            rows = conn.execute(select(edges_table)).mappings().all()
            edge_ids = [row["id"] for row in rows if _is_linker_edge(row)]
            if not edge_ids:
                return 0
            conn.execute(delete(edges_table).where(edges_table.c.id.in_(edge_ids)))
            return len(edge_ids)

    def replace_linker_edges(self, edges: list[Edge], nodes: dict[str, Node] | None = None) -> None:
        """Replace persisted linker edges without rewriting the node table."""
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        from crossgraph.evidence import annotate_edge

        self.delete_linker_edges()
        persisted = []
        for edge in edges:
            if edge.src == edge.dst and edge.extra.get("unresolved"):
                continue
            src = nodes.get(edge.src) if nodes is not None else self.get_node(edge.src)
            dst = nodes.get(edge.dst) if nodes is not None else self.get_node(edge.dst)
            annotate_edge(edge, src, dst)
            persisted.append(edge)
        if not persisted:
            return
        with self.engine.begin() as conn:
            conn.execute(edges_table.insert(), [_edge_row(edge) for edge in persisted])

    def gc_orphan_shared(self) -> int:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            return self._gc_orphan_shared(conn)

    def update_counts(self, extra_meta: dict[str, Any] | None = None) -> None:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            node_count = conn.execute(select(nodes_table.c.id)).all()
            edge_count = conn.execute(select(edges_table.c.id)).all()
            payload = {
                "node_count": len(node_count),
                "edge_count": len(edge_count),
                **(extra_meta or {}),
            }
            for key, value in payload.items():
                conn.execute(delete(meta_table).where(meta_table.c.key == key))
                conn.execute(meta_table.insert(), {"key": key, "value": json.dumps(value)})

    def get_repo_scan_state(self, repo_name: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            try:
                row = (
                    conn.execute(
                        select(scan_repos_table).where(scan_repos_table.c.repo_name == repo_name)
                    )
                    .mappings()
                    .first()
                )
            except SQLAlchemyError:
                return None
        return dict(row) if row else None

    def list_repo_scan_states(self) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            try:
                rows = conn.execute(select(scan_repos_table)).mappings().all()
            except SQLAlchemyError:
                return []
        return [dict(row) for row in rows]

    def upsert_repo_scan_state(
        self,
        repo_name: str,
        *,
        repo_path: str | None = None,
        last_commit_sha: str | None = None,
        last_scanned_at: str | None = None,
    ) -> None:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            conn.execute(delete(scan_repos_table).where(scan_repos_table.c.repo_name == repo_name))
            conn.execute(
                scan_repos_table.insert(),
                {
                    "repo_name": repo_name,
                    "repo_path": repo_path,
                    "last_commit_sha": last_commit_sha,
                    "last_scanned_at": last_scanned_at,
                },
            )

    def get_file_hashes(self, repo_name: str) -> dict[str, dict[str, Any]]:
        with self.engine.connect() as conn:
            try:
                rows = (
                    conn.execute(
                        select(file_hashes_table).where(file_hashes_table.c.repo_name == repo_name)
                    )
                    .mappings()
                    .all()
                )
            except SQLAlchemyError:
                return {}
        return {
            row["file_path"]: {
                "content_sha256": row["content_sha256"],
                "mtime": row["mtime"],
            }
            for row in rows
        }

    def upsert_file_hash(
        self,
        repo_name: str,
        file_path: str,
        content_sha256: str,
        mtime: float | None,
    ) -> None:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            conn.execute(
                delete(file_hashes_table).where(
                    file_hashes_table.c.repo_name == repo_name,
                    file_hashes_table.c.file_path == file_path,
                )
            )
            conn.execute(
                file_hashes_table.insert(),
                {
                    "repo_name": repo_name,
                    "file_path": file_path,
                    "content_sha256": content_sha256,
                    "mtime": mtime,
                },
            )

    def delete_file_hash(self, repo_name: str, file_path: str) -> None:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            conn.execute(
                delete(file_hashes_table).where(
                    file_hashes_table.c.repo_name == repo_name,
                    file_hashes_table.c.file_path == file_path,
                )
            )

    def clear_scan_state(self, repo_name: str | None = None) -> None:
        if self.readonly:
            raise RuntimeError("Cannot write to a read-only CrossGraph store")
        with self.engine.begin() as conn:
            if repo_name is None:
                conn.execute(delete(file_hashes_table))
                conn.execute(delete(scan_repos_table))
                return
            conn.execute(delete(file_hashes_table).where(file_hashes_table.c.repo_name == repo_name))
            conn.execute(delete(scan_repos_table).where(scan_repos_table.c.repo_name == repo_name))

    def _insert_fts(self, conn: Any, nodes: Iterable[Node]) -> None:
        nodes = list(nodes)
        if not nodes:
            return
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
                for node in nodes
            ],
        )

    def _delete_nodes(self, conn: Any, node_ids: list[str]) -> int:
        if not node_ids:
            return 0
        conn.execute(
            delete(edges_table).where(
                edges_table.c.src.in_(node_ids) | edges_table.c.dst.in_(node_ids)
            )
        )
        conn.execute(delete(nodes_table).where(nodes_table.c.id.in_(node_ids)))
        if self.db_url.startswith("sqlite:"):
            for node_id in node_ids:
                conn.execute(text("DELETE FROM node_fts WHERE node_id = :node_id"), {"node_id": node_id})
        return len(node_ids)

    def _gc_orphan_shared(self, conn: Any) -> int:
        shared = {str(kind) for kind in SHARED_BOUNDARY_KINDS}
        nodes = conn.execute(select(nodes_table.c.id, nodes_table.c.kind)).all()
        referenced = {
            row[0]
            for row in conn.execute(select(edges_table.c.src)).all()
        } | {
            row[0]
            for row in conn.execute(select(edges_table.c.dst)).all()
        }
        orphans = [row.id for row in nodes if row.kind in shared and row.id not in referenced]
        return self._delete_nodes(conn, orphans)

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
        hydrate: bool = True,
    ) -> list[Edge]:
        if self._legacy_edge_schema:
            return self._list_edges_legacy(src=src, dst=dst, kind=kind)
        stmt = select(edges_table)
        if src:
            stmt = stmt.where(edges_table.c.src == src)
        if dst:
            stmt = stmt.where(edges_table.c.dst == dst)
        if kind:
            stmt = stmt.where(edges_table.c.kind == kind)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        edges = [_row_to_edge(row) for row in rows]
        if not hydrate:
            return edges
        return [self._hydrate_edge(edge) for edge in edges]

    def _list_edges_legacy(
        self,
        *,
        src: str | None,
        dst: str | None,
        kind: str | None,
    ) -> list[Edge]:
        sql = "SELECT src, dst, kind, extra FROM edges WHERE 1=1"
        params: dict[str, Any] = {}
        if src:
            sql += " AND src = :src"
            params["src"] = src
        if dst:
            sql += " AND dst = :dst"
            params["dst"] = dst
        if kind:
            sql += " AND kind = :kind"
            params["kind"] = kind
        with self.engine.connect() as conn:
            rows = conn.execute(text(sql), params).mappings().all()
        return [self._hydrate_edge(_row_to_edge(row)) for row in rows]

    def _hydrate_edge(self, edge: Edge) -> Edge:
        src = self.get_node(edge.src)
        dst = self.get_node(edge.dst)
        return annotate_edge(edge, src, dst)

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


def _merge_node(existing: Node, incoming: Node) -> Node:
    extra = {**(existing.extra or {}), **(incoming.extra or {})}
    if existing.kind == NodeKind.ARTIFACT:
        extra["is_bom"] = bool((existing.extra or {}).get("is_bom") or (incoming.extra or {}).get("is_bom"))
        if (existing.extra or {}).get("internal") or (incoming.extra or {}).get("internal"):
            extra["internal"] = True
    return Node(
        id=existing.id,
        kind=existing.kind,
        name=incoming.name or existing.name,
        qualified_name=incoming.qualified_name or existing.qualified_name,
        repo=existing.repo or incoming.repo,
        path=existing.path or incoming.path,
        language=existing.language or incoming.language,
        symbol_kind=existing.symbol_kind or incoming.symbol_kind,
        start_line=existing.start_line if existing.start_line is not None else incoming.start_line,
        end_line=existing.end_line if existing.end_line is not None else incoming.end_line,
        extra=extra,
    )


def _is_linker_edge(row: Any) -> bool:
    extra = row["extra"] or {}
    if isinstance(extra, str):
        extra = json.loads(extra)
    kind = str(row["kind"])
    if kind in {str(item) for item in LINKER_EDGE_KINDS}:
        return True
    if extra.get("linked") and kind in {
        str(EdgeKind.OPENAPI_DEFINES),
        str(EdgeKind.RABBITMQ_PUBLISHES),
        str(EdgeKind.DEPENDS_ON),
        str(EdgeKind.INHERITS),
        str(EdgeKind.HTTP_CALLS),
        str(EdgeKind.BPMN_DELEGATES_TO),
        str(EdgeKind.PROVIDES_ARTIFACT),
        str(EdgeKind.DEPENDS_ON_ARTIFACT),
        str(EdgeKind.IMPORTS_BOM),
        str(EdgeKind.SOAP_DEFINES),
        str(EdgeKind.SOAP_IMPLEMENTS),
        str(EdgeKind.SOAP_CALLS),
        str(EdgeKind.SCHEMA_DEFINES),
        str(EdgeKind.SCHEMA_USES),
    }:
        return True
    return bool(extra.get("caller") and kind == str(EdgeKind.HTTP_CALLS))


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
    extra = dict(edge.extra or {})
    if edge.rule:
        extra.setdefault("rule", edge.rule)
    if edge.confidence is not None:
        extra.setdefault("confidence", edge.confidence)
    return {
        "src": edge.src,
        "dst": edge.dst,
        "kind": str(edge.kind),
        "extra": extra,
        "confidence": edge.confidence,
        "rule": edge.rule,
        "evidence": edge.evidence or [],
    }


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
    evidence = row["evidence"] if "evidence" in row else extra.get("evidence")
    if isinstance(evidence, str):
        try:
            evidence = json.loads(evidence)
        except json.JSONDecodeError:
            evidence = []
    if not isinstance(evidence, list):
        evidence = []
    confidence = row["confidence"] if "confidence" in row else extra.get("confidence")
    try:
        confidence_value = float(confidence) if confidence is not None else None
    except (TypeError, ValueError):
        confidence_value = None
    rule = row["rule"] if "rule" in row else extra.get("rule")
    return Edge(
        src=row["src"],
        dst=row["dst"],
        kind=EdgeKind(row["kind"]),
        extra=extra,
        confidence=confidence_value,
        rule=str(rule) if rule else None,
        evidence=evidence,
    )


def _fts_query(query: str) -> str:
    tokens = [token for token in query.replace('"', " ").split() if token]
    if not tokens:
        return query
    return " ".join(f'"{token}"*' for token in tokens)


def load_graph(store: GraphStore) -> Graph:
    graph = Graph()
    for node in store.list_nodes():
        graph.add_node(node)
    for edge in store.list_edges(hydrate=False):
        graph.edges[edge.key] = edge
    return graph


def iter_kind(nodes: Iterable[Node], kind: NodeKind) -> list[Node]:
    return [node for node in nodes if node.kind == kind]
