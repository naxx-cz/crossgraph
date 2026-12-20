from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.extract.datastores.elasticsearch import extract_elasticsearch
from crossgraph.extract.datastores.extract import extract_datastores
from crossgraph.extract.datastores.keys import normalize_redis_key, resolve_key_expr
from crossgraph.extract.datastores.mongo import extract_mongo
from crossgraph.extract.datastores.redis import extract_redis
from crossgraph.extract.datastores.s3 import extract_s3
from crossgraph.extract.languages import language_for_path
from crossgraph.extract.pipeline import extract_file
from crossgraph.models import EdgeKind, NodeKind

FIXTURES = Path(__file__).parent / "fixtures" / "datastores-multi-repo"


def _ctx(source: str, *, name: str, repo: str = "sample") -> FileContext:
    path = FIXTURES / name
    return FileContext(
        repo=repo,
        repo_root=FIXTURES,
        path=path,
        relative_path=name,
        language=language_for_path(name),
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def _names(extraction, kind: NodeKind) -> set[str]:
    return {node.name for node in extraction.nodes if node.kind == kind}


def _edge_names(extraction, edge_kind: EdgeKind, node_kind: NodeKind) -> set[str]:
    ids = {edge.dst for edge in extraction.edges if edge.kind == edge_kind}
    return {node.name for node in extraction.nodes if node.id in ids and node.kind == node_kind}


def test_normalize_redis_keys_from_templates_and_concat() -> None:
    assert normalize_redis_key("order:${id}") == "order:{}"
    assert normalize_redis_key("order:{id}") == "order:{}"
    assert normalize_redis_key("session:%s") == "session:{}"
    assert resolve_key_expr('"order:" + id') == "order:{}"
    assert resolve_key_expr("`order:${id}`") == "order:{}"
    assert resolve_key_expr('f"order:{id}"') == "order:{}"
    assert resolve_key_expr('String.format("cache:users:%s", id)') == "cache:users:{}"
    assert normalize_redis_key("events", channel=True) == "channel:events"


def test_java_redis_template_cache_and_redisson() -> None:
    source = """
    import org.springframework.data.redis.core.StringRedisTemplate;
    import org.springframework.cache.annotation.Cacheable;
    class OrderCache {
      private final StringRedisTemplate redisTemplate;
      @Cacheable("users")
      public String load(String id) {
        redisTemplate.opsForValue().set("order:" + id, "1");
        return redisTemplate.opsForValue().get("order:" + id);
      }
      public void hash(String id) {
        redisTemplate.opsForHash().put("session:" + id, "token", "x");
        redisTemplate.delete("session:" + id);
        redisTemplate.convertAndSend("events", "payload");
      }
    }
    """
    extraction = extract_redis(_ctx(source, name="OrderCache.java"))
    assert "users" in _edge_names(extraction, EdgeKind.REDIS_READS, NodeKind.REDIS_KEY)
    assert "order:{}" in _edge_names(extraction, EdgeKind.REDIS_WRITES, NodeKind.REDIS_KEY)
    assert "order:{}" in _edge_names(extraction, EdgeKind.REDIS_READS, NodeKind.REDIS_KEY)
    assert "session:{}" in _edge_names(extraction, EdgeKind.REDIS_WRITES, NodeKind.REDIS_KEY)
    assert "channel:events" in _edge_names(extraction, EdgeKind.REDIS_PUBLISHES, NodeKind.REDIS_KEY)

    redisson = """
    import org.redisson.api.RedissonClient;
    class Buckets {
      void run(RedissonClient redisson) {
        redisson.getBucket("cache:users:" + id).get();
        redisson.getMap("maps:orders").put("a", "b");
        redisson.getTopic("events").publish("x");
      }
    }
    """
    redisson_extraction = extract_redis(_ctx(redisson, name="Buckets.java"))
    assert "cache:users:{}" in _names(redisson_extraction, NodeKind.REDIS_KEY)
    assert "maps:orders" in _names(redisson_extraction, NodeKind.REDIS_KEY)
    assert "channel:events" in _edge_names(
        redisson_extraction, EdgeKind.REDIS_PUBLISHES, NodeKind.REDIS_KEY
    )


def test_python_redis_and_streams() -> None:
    source = """
    import redis
    r = redis.Redis()
    r.set(f"order:{order_id}", "1")
    r.get("order:" + order_id)
    r.hset("session:abc", "token", "x")
    r.hget("session:abc", "token")
    r.delete("session:abc")
    r.publish("events", "payload")
    r.subscribe("events")
    r.xadd("orders-stream", {"id": "1"})
    r.xread({"orders-stream": "0-0"})
    """
    extraction = extract_redis(_ctx(source, name="cache.py"))
    assert "order:{}" in _edge_names(extraction, EdgeKind.REDIS_WRITES, NodeKind.REDIS_KEY)
    assert "order:{}" in _edge_names(extraction, EdgeKind.REDIS_READS, NodeKind.REDIS_KEY)
    assert "session:abc" in _names(extraction, NodeKind.REDIS_KEY)
    assert "channel:events" in _edge_names(extraction, EdgeKind.REDIS_PUBLISHES, NodeKind.REDIS_KEY)
    assert "channel:events" in _edge_names(extraction, EdgeKind.REDIS_SUBSCRIBES, NodeKind.REDIS_KEY)
    assert "orders-stream" in _names(extraction, NodeKind.REDIS_KEY)


def test_js_and_go_redis() -> None:
    js = """
    import Redis from "ioredis";
    const redis = new Redis();
    await redis.set(`order:${id}`, "1");
    await redis.get("order:" + id);
    await redis.hset("session:abc", "token", "x");
    await redis.del("session:abc");
    await redis.publish("events", "payload");
    await redis.subscribe("events");
    """
    js_extraction = extract_redis(_ctx(js, name="cache.ts"))
    assert "order:{}" in _names(js_extraction, NodeKind.REDIS_KEY)
    assert "channel:events" in _edge_names(js_extraction, EdgeKind.REDIS_SUBSCRIBES, NodeKind.REDIS_KEY)

    go = """
    package main
    import "github.com/redis/go-redis/v9"
    func run(rdb *redis.Client, ctx context.Context, id string) {
      rdb.Set(ctx, "order:"+id, "1", 0)
      rdb.Get(ctx, "order:"+id)
      rdb.HSet(ctx, "session:abc", "token", "x")
      rdb.Publish(ctx, "events", "payload")
      rdb.Subscribe(ctx, "events")
    }
    """
    go_extraction = extract_redis(_ctx(go, name="cache.go"))
    assert "order:{}" in _edge_names(go_extraction, EdgeKind.REDIS_WRITES, NodeKind.REDIS_KEY)
    assert "order:{}" in _edge_names(go_extraction, EdgeKind.REDIS_READS, NodeKind.REDIS_KEY)
    assert "channel:events" in _names(go_extraction, NodeKind.REDIS_KEY)


def test_csharp_redis() -> None:
    source = """
    using StackExchange.Redis;
    class Cache {
      void Run(IDatabase db, ISubscriber sub, string id) {
        db.StringSet("order:" + id, "1");
        db.StringGet("order:" + id);
        db.HashSet("session:abc", "token", "x");
        db.KeyDelete("session:abc");
        sub.Publish("events", "payload");
        sub.Subscribe("events");
      }
    }
    """
    extraction = extract_redis(_ctx(source, name="Cache.cs"))
    assert "order:{}" in _names(extraction, NodeKind.REDIS_KEY)
    assert "channel:events" in _edge_names(extraction, EdgeKind.REDIS_PUBLISHES, NodeKind.REDIS_KEY)


def test_mongo_extractors_across_languages() -> None:
    java = """
    import org.springframework.data.mongodb.core.MongoTemplate;
    import org.springframework.data.mongodb.core.mapping.Document;
    @Document(collection = "policies")
    class Policy {}
    class Repo {
      void run(MongoTemplate mongoTemplate, MongoDatabase database) {
        mongoTemplate.find(query, Policy.class, "policies");
        mongoTemplate.save(policy, "policies");
        database.getCollection("policies");
      }
    }
    """
    java_extraction = extract_mongo(_ctx(java, name="Policy.java"))
    assert "policies" in _names(java_extraction, NodeKind.MONGO_COLLECTION)
    assert "policies" in _edge_names(java_extraction, EdgeKind.MONGO_READS, NodeKind.MONGO_COLLECTION)
    assert "policies" in _edge_names(java_extraction, EdgeKind.MONGO_WRITES, NodeKind.MONGO_COLLECTION)

    python = """
    from pymongo import MongoClient
    db = MongoClient().app
    db["policies"].find({})
    db["policies"].insert_one({"id": 1})
    db.get_collection("policies").update_one({}, {"$set": {"ok": True}})
    """
    py_extraction = extract_mongo(_ctx(python, name="mongo.py"))
    assert "policies" in _edge_names(py_extraction, EdgeKind.MONGO_READS, NodeKind.MONGO_COLLECTION)
    assert "policies" in _edge_names(py_extraction, EdgeKind.MONGO_WRITES, NodeKind.MONGO_COLLECTION)

    ts = """
    import mongoose from "mongoose";
    const schema = new mongoose.Schema({ name: String }, { collection: "policies" });
    mongoose.model("Policy", schema, "policies");
    db.collection("policies");
    """
    ts_extraction = extract_mongo(_ctx(ts, name="policy.ts"))
    assert "policies" in _names(ts_extraction, NodeKind.MONGO_COLLECTION)

    go = """
    package main
    func run(db *mongo.Database) {
      db.Collection("policies").Find(ctx, filter)
    }
    """
    go_extraction = extract_mongo(_ctx(go, name="mongo.go"))
    assert "policies" in _names(go_extraction, NodeKind.MONGO_COLLECTION)

    csharp = """
    using MongoDB.Driver;
    class Repo {
      void Run(IMongoDatabase database) {
        database.GetCollection<Policy>("policies").Find(FilterDefinition<Policy>.Empty);
      }
    }
    """
    cs_extraction = extract_mongo(_ctx(csharp, name="Repo.cs"))
    assert "policies" in _names(cs_extraction, NodeKind.MONGO_COLLECTION)


def test_elasticsearch_extractors_across_languages() -> None:
    java = """
    import org.springframework.data.elasticsearch.annotations.Document;
    @Document(indexName = "orders-index")
    class OrderDoc {}
    class Search {
      void run(ElasticsearchClient elasticsearchClient) {
        elasticsearchClient.search(s -> s.index("orders-index"), OrderDoc.class);
        elasticsearchClient.index(i -> i.index("orders-index"));
      }
    }
    """
    java_extraction = extract_elasticsearch(_ctx(java, name="OrderDoc.java"))
    assert "orders-index" in _names(java_extraction, NodeKind.ELASTICSEARCH_INDEX)

    python = """
    from elasticsearch import Elasticsearch
    es = Elasticsearch()
    es.index(index="orders-index", document={"id": 1})
    es.search(index="orders-index", query={"match_all": {}})
    es.update(index="orders-index", id="1", doc={"ok": True})
    es.delete(index="orders-index", id="1")
    """
    py_extraction = extract_elasticsearch(_ctx(python, name="es.py"))
    assert "orders-index" in _edge_names(
        py_extraction, EdgeKind.ELASTICSEARCH_READS, NodeKind.ELASTICSEARCH_INDEX
    )
    assert "orders-index" in _edge_names(
        py_extraction, EdgeKind.ELASTICSEARCH_WRITES, NodeKind.ELASTICSEARCH_INDEX
    )

    ts = """
    import { Client } from "@elastic/elasticsearch";
    const client = new Client({ node: "http://localhost:9200" });
    await client.index({ index: "orders-index", document: { id: 1 } });
    await client.search({ index: "orders-index", query: { match_all: {} } });
    """
    ts_extraction = extract_elasticsearch(_ctx(ts, name="es.ts"))
    assert "orders-index" in _names(ts_extraction, NodeKind.ELASTICSEARCH_INDEX)

    go = """
    package main
    func run(es *elasticsearch.Client) {
      es.Index("orders-index", body)
      es.Search(es.Search.WithIndex("orders-index"))
    }
    """
    go_extraction = extract_elasticsearch(_ctx(go, name="es.go"))
    assert "orders-index" in _names(go_extraction, NodeKind.ELASTICSEARCH_INDEX)


def test_s3_extractors_across_languages() -> None:
    java = """
    import software.amazon.awssdk.services.s3.S3Client;
    import software.amazon.awssdk.services.s3.model.PutObjectRequest;
    class Store {
      void run(S3Client s3Client) {
        s3Client.putObject(PutObjectRequest.builder().bucket("invoice-pdfs").key("a.pdf").build(), body);
      }
    }
    """
    java_extraction = extract_s3(_ctx(java, name="Store.java"))
    assert "invoice-pdfs" in _edge_names(java_extraction, EdgeKind.S3_WRITES, NodeKind.S3_BUCKET)

    python = """
    import boto3
    s3 = boto3.client("s3")
    s3.put_object(Bucket="invoice-pdfs", Key="a.pdf", Body=b"x")
    s3.get_object(Bucket="invoice-pdfs", Key="a.pdf")
    s3.upload_file("a.pdf", Bucket="invoice-pdfs", Key="a.pdf")
    s3.download_file(Bucket="invoice-pdfs", Key="a.pdf", Filename="a.pdf")
    """
    py_extraction = extract_s3(_ctx(python, name="s3.py"))
    assert "invoice-pdfs" in _edge_names(py_extraction, EdgeKind.S3_WRITES, NodeKind.S3_BUCKET)
    assert "invoice-pdfs" in _edge_names(py_extraction, EdgeKind.S3_READS, NodeKind.S3_BUCKET)

    ts = """
    import { S3Client, PutObjectCommand, GetObjectCommand, DeleteObjectCommand } from "@aws-sdk/client-s3";
    const client = new S3Client({});
    await client.send(new PutObjectCommand({ Bucket: "invoice-pdfs", Key: "a.pdf" }));
    await client.send(new GetObjectCommand({ Bucket: "invoice-pdfs", Key: "a.pdf" }));
    await client.send(new DeleteObjectCommand({ Bucket: "invoice-pdfs", Key: "a.pdf" }));
    """
    ts_extraction = extract_s3(_ctx(ts, name="s3.ts"))
    assert "invoice-pdfs" in _names(ts_extraction, NodeKind.S3_BUCKET)

    go = """
    package main
    func run() {
      _ = &s3.PutObjectInput{Bucket: aws.String("invoice-pdfs")}
      _ = &s3.GetObjectInput{Bucket: aws.String("invoice-pdfs")}
    }
    """
    go_extraction = extract_s3(_ctx(go, name="s3.go"))
    assert "invoice-pdfs" in _names(go_extraction, NodeKind.S3_BUCKET)

    csharp = """
    using Amazon.S3.Model;
    class Store {
      void Run() {
        var put = new PutObjectRequest { BucketName = "invoice-pdfs", Key = "a.pdf" };
        var get = new GetObjectRequest { BucketName = "invoice-pdfs", Key = "a.pdf" };
      }
    }
    """
    cs_extraction = extract_s3(_ctx(csharp, name="Store.cs"))
    assert "invoice-pdfs" in _edge_names(cs_extraction, EdgeKind.S3_WRITES, NodeKind.S3_BUCKET)
    assert "invoice-pdfs" in _edge_names(cs_extraction, EdgeKind.S3_READS, NodeKind.S3_BUCKET)


def test_pipeline_extracts_datastore_boundaries() -> None:
    source = """
    import redis
    r = redis.Redis()
    r.get("cache:users:{}")
    """
    extraction = extract_file(_ctx(source, name="pipeline.py"))
    assert any(node.kind == NodeKind.REDIS_KEY and node.name == "cache:users:{}" for node in extraction.nodes)
    combined = extract_datastores(_ctx(source, name="pipeline.py"))
    assert combined.nodes
