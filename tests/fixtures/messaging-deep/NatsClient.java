package com.example.streams;

import io.nats.client.Connection;
import io.nats.client.JetStream;

public class NatsClient {
    public void flow(Connection nc, JetStream js) throws Exception {
        nc.publish("orders.created", "x".getBytes());
        nc.request("orders.created", "x".getBytes());
        nc.subscribe("orders.created");
        js.publish("orders.created", "x".getBytes());
        js.subscribe("orders.created");
    }
}
