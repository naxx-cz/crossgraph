from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from confluent_kafka import Consumer, Producer
from kafka import KafkaConsumer, KafkaProducer


def confluent_flow() -> None:
    producer = Producer({"bootstrap.servers": "kafka:9092"})
    producer.produce("confluent-orders", b"payload")
    consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "g"})
    consumer.subscribe(["confluent-orders"])


def kafka_python_flow() -> None:
    producer = KafkaProducer(bootstrap_servers="kafka:9092")
    producer.send("py-orders", b"payload")
    consumer = KafkaConsumer("py-orders", bootstrap_servers="kafka:9092")
    consumer.subscribe(["py-orders"])


async def aio_flow() -> None:
    producer = AIOKafkaProducer(bootstrap_servers="kafka:9092")
    await producer.send_and_wait("aio-orders", b"payload")
    consumer = AIOKafkaConsumer("aio-orders", bootstrap_servers="kafka:9092")
    consumer.subscribe(["aio-orders"])
