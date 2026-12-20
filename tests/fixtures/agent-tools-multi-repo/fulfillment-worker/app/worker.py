import boto3
from kafka import KafkaConsumer
from sqlalchemy import text

engine = None


def consume_order_events() -> None:
    consumer = KafkaConsumer("order-events", bootstrap_servers="kafka:9092")
    for _message in consumer:
        persist_order()
        archive_receipt()
        break


def persist_order() -> None:
    if engine is None:
        return
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO orders (id, sku, qty) VALUES (2, 'sku-2', 1)"))
        connection.execute(text("SELECT id, sku, qty FROM orders WHERE sku = :sku"), {"sku": "sku-2"})


def archive_receipt() -> None:
    client = boto3.client("s3")
    client.put_object(Bucket="order-archive", Key="receipt.json", Body=b"{}")
