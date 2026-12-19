import pika
from kafka import KafkaConsumer


def start_consumers() -> None:
    consume_order_events()
    consume_order_notifications()


def consume_order_events() -> None:
    consumer = KafkaConsumer("order-events", bootstrap_servers="kafka:9092")
    for _message in consumer:
        break


def consume_order_notifications() -> None:
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()
    channel.exchange_declare(exchange="orders.exchange", exchange_type="topic")
    channel.queue_declare(queue="orders.queue")
    channel.queue_bind(
        queue="orders.queue",
        exchange="orders.exchange",
        routing_key="order.created",
    )
    channel.basic_consume(queue="orders.queue", on_message_callback=lambda *args: None)
