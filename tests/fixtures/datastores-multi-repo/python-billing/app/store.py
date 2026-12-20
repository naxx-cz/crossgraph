import boto3
import redis
from elasticsearch import Elasticsearch
from pymongo import MongoClient

r = redis.Redis()
db = MongoClient()["billing"]
es = Elasticsearch()
s3 = boto3.client("s3")


def load_order(order_id: str) -> str | None:
    cached = r.get(f"order:{order_id}")
    r.get("users")
    policy = db["policies"].find_one({"order_id": order_id})
    hits = es.search(index="orders-index", query={"match": {"order_id": order_id}})
    invoice = s3.get_object(Bucket="invoice-pdfs", Key=f"{order_id}.pdf")
    return cached or str(policy) or str(hits) or str(invoice)


def write_policy(doc: dict) -> None:
    db["policies"].insert_one(doc)
    es.index(index="orders-index", document=doc)
