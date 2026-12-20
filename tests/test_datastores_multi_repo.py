from __future__ import annotations

import shutil
from pathlib import Path

from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import reindex_workspace, scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "datastores-multi-repo"


def test_datastore_cross_repo_trace_and_blast_radius(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        redis_keys = {node.name: node for node in store.list_nodes(kind=NodeKind.REDIS_KEY)}
        assert "order:{}" in redis_keys
        assert "users" in redis_keys
        assert "channel:order-events" in redis_keys

        collections = {node.name: node for node in store.list_nodes(kind=NodeKind.MONGO_COLLECTION)}
        assert "policies" in collections
        indices = {node.name: node for node in store.list_nodes(kind=NodeKind.ELASTICSEARCH_INDEX)}
        assert "orders-index" in indices
        buckets = {node.name: node for node in store.list_nodes(kind=NodeKind.S3_BUCKET)}
        assert "invoice-pdfs" in buckets

        redis_writes = store.list_edges(kind=EdgeKind.REDIS_WRITES)
        redis_reads = store.list_edges(kind=EdgeKind.REDIS_READS)
        write_repos = {
            store.get_node(edge.src).repo
            for edge in redis_writes
            if store.get_node(edge.src) and edge.dst == redis_keys["order:{}"].id
        }
        read_repos = {
            store.get_node(edge.src).repo
            for edge in redis_reads
            if store.get_node(edge.src) and edge.dst == redis_keys["order:{}"].id
        }
        assert "java-orders" in write_repos
        assert "python-billing" in read_repos
        assert "ts-gateway" in read_repos or "go-fulfillment" in read_repos

        mongo_repos = {
            store.get_node(edge.src).repo
            for edge in (
                *store.list_edges(kind=EdgeKind.MONGO_READS),
                *store.list_edges(kind=EdgeKind.MONGO_WRITES),
            )
            if store.get_node(edge.src) and edge.dst == collections["policies"].id
        }
        assert {"java-orders", "python-billing", "ts-gateway", "go-fulfillment"} <= mongo_repos

        es_repos = {
            store.get_node(edge.src).repo
            for edge in (
                *store.list_edges(kind=EdgeKind.ELASTICSEARCH_READS),
                *store.list_edges(kind=EdgeKind.ELASTICSEARCH_WRITES),
            )
            if store.get_node(edge.src) and edge.dst == indices["orders-index"].id
        }
        assert "python-billing" in es_repos
        assert "ts-gateway" in es_repos
        assert "go-fulfillment" in es_repos

        s3_write_repos = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.S3_WRITES)
            if store.get_node(edge.src) and edge.dst == buckets["invoice-pdfs"].id
        }
        s3_read_repos = {
            store.get_node(edge.src).repo
            for edge in store.list_edges(kind=EdgeKind.S3_READS)
            if store.get_node(edge.src) and edge.dst == buckets["invoice-pdfs"].id
        }
        assert "java-orders" in s3_write_repos
        assert "python-billing" in s3_read_repos
        assert "go-fulfillment" in s3_read_repos

        queries = QueryService(store)
        redis_boundaries = queries.list_boundaries(kind=NodeKind.REDIS_KEY)
        assert any(item["name"] == "order:{}" for item in redis_boundaries)
        mongo_boundaries = queries.list_boundaries(kind="mongo_collection")
        assert any(item["name"] == "policies" for item in mongo_boundaries)
        es_boundaries = queries.list_boundaries(kind=NodeKind.ELASTICSEARCH_INDEX)
        assert any(item["name"] == "orders-index" for item in es_boundaries)
        s3_boundaries = queries.list_boundaries(kind="s3_bucket")
        assert any(item["name"] == "invoice-pdfs" for item in s3_boundaries)

        redis_trace = queries.trace_cross_repo("order:{}")
        assert "error" not in redis_trace
        assert "java-orders" in redis_trace["repos"]
        assert "python-billing" in redis_trace["repos"]

        redis_blast = queries.blast_radius("order:{}")
        redis_affected = set(redis_blast["affected_repos"])
        assert "java-orders" in redis_affected
        assert "python-billing" in redis_affected

        mongo_trace = queries.trace_cross_repo("policies")
        assert "java-orders" in mongo_trace["repos"]
        assert "python-billing" in mongo_trace["repos"]
        mongo_blast = queries.blast_radius("policies")
        assert {"java-orders", "python-billing"} <= set(mongo_blast["affected_repos"])

        es_blast = queries.blast_radius("orders-index")
        assert "python-billing" in es_blast["affected_repos"]
        assert "ts-gateway" in es_blast["affected_repos"]

        s3_trace = queries.trace_cross_repo("invoice-pdfs")
        assert "java-orders" in s3_trace["repos"]
        assert "python-billing" in s3_trace["repos"]
        s3_blast = queries.blast_radius("invoice-pdfs")
        assert "java-orders" in s3_blast["affected_repos"]
        assert "python-billing" in s3_blast["affected_repos"]
    finally:
        store.close()


def test_incremental_scan_picks_up_modified_redis_key(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    for child in FIXTURE.iterdir():
        target = workspace / child.name
        if child.is_dir():
            shutil.copytree(child, target)
        else:
            target.write_text(child.read_text(encoding="utf-8"), encoding="utf-8")
    db_path = tmp_path / "graph.db"
    config_path = workspace / "crossgraph.yaml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace(
            "sqlite:///./.crossgraph/graph.db",
            f"sqlite:///{db_path}",
        ),
        encoding="utf-8",
    )
    config = load_config(config_path=config_path)
    first = reindex_workspace(config=config, db_url=f"sqlite:///{db_path}")
    first.store.close()

    store_py = workspace / "python-billing" / "app" / "store.py"
    store_py.write_text(
        store_py.read_text(encoding="utf-8") + '\n    r.get("invoice:{}")\n',
        encoding="utf-8",
    )
    second = reindex_workspace(config=config, db_url=f"sqlite:///{db_path}")
    try:
        assert second.stats.files_modified >= 1
        keys = {node.name for node in second.store.list_nodes(kind=NodeKind.REDIS_KEY)}
        assert "invoice:{}" in keys
        assert "order:{}" in keys
    finally:
        second.store.close()
