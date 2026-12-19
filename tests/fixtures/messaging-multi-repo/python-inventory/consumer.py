from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
import nats


async def consume_orders() -> None:
    consumer = AIOKafkaConsumer("order-events", bootstrap_servers="kafka:9092")
    producer = AIOKafkaProducer(bootstrap_servers="kafka:9092")
    await producer.send_and_wait("inventory-events", b"reserved")
    async for _message in consumer:
        break


async def publish_status(nc) -> None:
    await nc.publish("orders.created", b"created")
