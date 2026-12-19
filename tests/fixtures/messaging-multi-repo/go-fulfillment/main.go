package main

import (
	"github.com/nats-io/nats.go"
	"github.com/segmentio/kafka-go"
)

func consumeOrders() {
	reader := kafka.NewReader(kafka.ReaderConfig{
		Brokers: []string{"kafka:9092"},
		Topic:   "order-events",
	})
	_ = reader
}

func subscribeCreated(nc *nats.Conn) {
	_, _ = nc.Subscribe("orders.created", func(msg *nats.Msg) {})
}

func main() {
	consumeOrders()
}
