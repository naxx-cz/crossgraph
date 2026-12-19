package main

import "github.com/nats-io/nats.go"

func natsFlow(nc *nats.Conn, js nats.JetStreamContext) {
	_ = nc.Publish("orders.created", []byte("x"))
	_, _ = nc.Request("orders.created", []byte("x"), 0)
	_, _ = nc.Subscribe("orders.created", func(msg *nats.Msg) {})
	_ = js.Publish("orders.created", []byte("x"))
	_, _ = js.Subscribe("orders.created", func(msg *nats.Msg) {})
}
