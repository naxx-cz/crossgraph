"""Shared helpers for emitting datastore boundary nodes and edges."""

from __future__ import annotations

from crossgraph.extract.base import Extraction
from crossgraph.ids import (
    elasticsearch_index_id,
    mongo_collection_id,
    redis_key_id,
    s3_bucket_id,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def add_redis(
    result: Extraction,
    owner: str,
    key: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    key = key.strip()
    if not key:
        return
    node = Node(
        id=redis_key_id(key),
        kind=NodeKind.REDIS_KEY,
        name=key,
        qualified_name=key,
        extra={"key": key},
    )
    result.nodes.append(node)
    kind = {
        "read": EdgeKind.REDIS_READS,
        "write": EdgeKind.REDIS_WRITES,
        "publish": EdgeKind.REDIS_PUBLISHES,
        "subscribe": EdgeKind.REDIS_SUBSCRIBES,
    }.get(role, EdgeKind.REDIS_READS)
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_mongo(
    result: Extraction,
    owner: str,
    collection: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    collection = collection.strip()
    if not collection:
        return
    node = Node(
        id=mongo_collection_id(collection),
        kind=NodeKind.MONGO_COLLECTION,
        name=collection,
        qualified_name=collection,
        extra={"collection": collection},
    )
    result.nodes.append(node)
    kind = EdgeKind.MONGO_WRITES if role == "write" else EdgeKind.MONGO_READS
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_elasticsearch(
    result: Extraction,
    owner: str,
    index: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    index = index.strip()
    if not index:
        return
    node = Node(
        id=elasticsearch_index_id(index),
        kind=NodeKind.ELASTICSEARCH_INDEX,
        name=index,
        qualified_name=index,
        extra={"index": index},
    )
    result.nodes.append(node)
    kind = EdgeKind.ELASTICSEARCH_WRITES if role == "write" else EdgeKind.ELASTICSEARCH_READS
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))


def add_s3(
    result: Extraction,
    owner: str,
    bucket: str,
    role: str,
    line: int,
    extra: dict | None = None,
) -> None:
    bucket = bucket.strip()
    if not bucket:
        return
    node = Node(
        id=s3_bucket_id(bucket),
        kind=NodeKind.S3_BUCKET,
        name=bucket,
        qualified_name=bucket,
        extra={"bucket": bucket},
    )
    result.nodes.append(node)
    kind = EdgeKind.S3_WRITES if role == "write" else EdgeKind.S3_READS
    payload = {"line": line}
    if extra:
        payload.update(extra)
    result.edges.append(Edge(src=owner, dst=node.id, kind=kind, extra=payload))
