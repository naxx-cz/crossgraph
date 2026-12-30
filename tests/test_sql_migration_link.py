from __future__ import annotations

import shutil
from pathlib import Path

from crossgraph.config import load_config
from crossgraph.extract.base import FileContext
from crossgraph.extract.sql import extract_sql
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import reindex_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "sql-migration-link"
MIGRATION = "src/main/resources/db/migration/V2__payments.sql"


def _copy_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURE, workspace)
    return workspace


def _scan(workspace: Path, db_url: str, *, full: bool = False):
    config = load_config(config_path=workspace / "crossgraph.yaml")
    return reindex_workspace(config=config, db_url=db_url, full=full)


def _add_backtick_migration(workspace: Path) -> None:
    path = workspace / "schema" / MIGRATION
    path.write_text(
        "CREATE TABLE `payments` (\n"
        "    `id` BIGINT PRIMARY KEY,\n"
        "    `user_id` BIGINT NOT NULL,\n"
        "    `amount` INT NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )


def _add_schema_qualified_migration(workspace: Path) -> None:
    path = workspace / "schema" / MIGRATION
    path.write_text(
        "CREATE TABLE public.payments (\n"
        "    id BIGINT PRIMARY KEY,\n"
        "    user_id BIGINT NOT NULL,\n"
        "    amount INT NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )


def _assert_payments_linked(store) -> None:
    defines = [
        edge
        for edge in store.list_edges(kind=EdgeKind.SQL_DEFINES)
        if edge.src.endswith(MIGRATION) or edge.src.endswith("V2__payments.sql")
    ]
    assert defines, "new migration should define the payments table"
    payment_ids = {edge.dst for edge in defines}
    reads = [
        edge
        for edge in store.list_edges(kind=EdgeKind.SQL_READS)
        if edge.src == "file:billing:app.py" and edge.dst in payment_ids
    ]
    assert reads, "billing should read the same payments table the migration defines"

    queries = QueryService(store)
    blast = queries.blast_radius("payments")
    assert "error" not in blast
    assert "schema" in blast["affected_repos"]
    assert "billing" in blast["affected_repos"]

    impact = queries.impact_of_diff("schema", changed_files=[MIGRATION])
    assert "error" not in impact
    impacted = {item["repo"] for item in impact["impacted_repos"]}
    assert "billing" in impacted
    tables = impact["touched_boundaries"].get("db_table") or []
    assert any(item["name"] == "payments" for item in tables)


def test_backtick_create_table_is_extracted() -> None:
    source = "CREATE TABLE `payments` (`id` BIGINT PRIMARY KEY);\n"
    ctx = FileContext(
        repo="schema",
        repo_root=Path("."),
        path=Path("V2__payments.sql"),
        relative_path="V2__payments.sql",
        language="sql",
        source=source,
        source_bytes=source.encode("utf-8"),
    )
    extraction = extract_sql(ctx)
    tables = {node.qualified_name for node in extraction.nodes if node.kind == NodeKind.DB_TABLE}
    assert "payments" in tables
    assert any(edge.kind == EdgeKind.SQL_DEFINES for edge in extraction.edges)


def test_incremental_backtick_migration_links_consuming_service(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    first = _scan(workspace, db_url)
    first.store.close()

    _add_backtick_migration(workspace)
    second = _scan(workspace, db_url)
    try:
        assert second.stats.files_added >= 1
        _assert_payments_linked(second.store)
    finally:
        second.store.close()

    full = _scan(workspace, db_url, full=True)
    try:
        _assert_payments_linked(full.store)
    finally:
        full.store.close()


def test_incremental_schema_qualified_migration_links_consuming_service(tmp_path: Path) -> None:
    workspace = _copy_workspace(tmp_path)
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    first = _scan(workspace, db_url)
    first.store.close()

    _add_schema_qualified_migration(workspace)
    second = _scan(workspace, db_url)
    try:
        assert second.stats.files_added >= 1
        _assert_payments_linked(second.store)
        tables = {node.qualified_name for node in second.store.list_nodes(kind=NodeKind.DB_TABLE)}
        assert "payments" in tables
        assert "public.payments" not in tables
    finally:
        second.store.close()
