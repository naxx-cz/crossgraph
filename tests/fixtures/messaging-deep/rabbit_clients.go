package main

import (
	"context"

	amqp "github.com/rabbitmq/amqp091-go"
)

func rabbit(ch *amqp.Channel) {
	_, _ = ch.QueueDeclare("go.queue", true, false, false, false, nil)
	_ = ch.ExchangeDeclare("go.exchange", "topic", true, false, false, false, nil)
	_ = ch.Publish("go.exchange", "order.created", false, false, amqp.Publishing{})
	_ = ch.PublishWithContext(context.Background(), "go.exchange", "order.created", false, false, amqp.Publishing{})
	_, _ = ch.Consume("go.queue", "", true, false, false, false, nil)
}
