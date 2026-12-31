package com.example.quarkus;

import org.eclipse.microprofile.reactive.messaging.Channel;
import org.eclipse.microprofile.reactive.messaging.Emitter;
import org.eclipse.microprofile.reactive.messaging.Incoming;
import org.eclipse.microprofile.reactive.messaging.Outgoing;

public class ItemMessaging {
    @Channel("items-out")
    Emitter<String> emitter;

    @Incoming("orders")
    void onOrder(String payload) {
        emitter.send(payload);
    }

    @Outgoing("items-out")
    String publish() {
        return "item";
    }
}
