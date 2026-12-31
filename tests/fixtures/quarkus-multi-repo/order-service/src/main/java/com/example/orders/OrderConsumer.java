package com.example.orders;

import org.eclipse.microprofile.reactive.messaging.Incoming;

public class OrderConsumer {
    @Incoming("orders")
    public void receive(String payload) {}
}
