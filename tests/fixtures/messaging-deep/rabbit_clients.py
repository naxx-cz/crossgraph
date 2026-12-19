import aio_pika
import pika


def pika_flow() -> None:
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()
    channel.exchange_declare(exchange="orders.exchange", exchange_type="topic")
    channel.queue_declare(queue="orders.queue")
    channel.basic_publish(exchange="orders.exchange", routing_key="order.created", body=b"x")
    channel.basic_consume(queue="orders.queue", on_message_callback=lambda *args: None)


async def aio_flow() -> None:
    connection = await aio_pika.connect_robust("amqp://guest:guest@rabbitmq/")
    channel = await connection.channel()
    queue = await channel.declare_queue("orders.queue")
    exchange = await channel.get_exchange("orders.exchange")
    await exchange.publish(aio_pika.Message(b"x"), routing_key="order.created")
    await queue.consume(lambda *_: None)
