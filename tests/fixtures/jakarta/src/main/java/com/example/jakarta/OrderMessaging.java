package com.example.jakarta;

import org.eclipse.microprofile.reactive.messaging.Incoming;
import org.eclipse.microprofile.reactive.messaging.Outgoing;

public class OrderMessaging {
    @Incoming("orders")
    public void receive(String payload) {}

    @Outgoing("billing")
    public String publish() {
        return "ok";
    }
}
