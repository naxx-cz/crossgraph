package com.example.quarkus;

import jakarta.enterprise.context.ApplicationScoped;
import org.eclipse.microprofile.reactive.messaging.Incoming;
import org.eclipse.microprofile.reactive.messaging.Outgoing;
import org.eclipse.microprofile.reactive.messaging.Channel;
import org.eclipse.microprofile.reactive.messaging.Emitter;

@ApplicationScoped
public class InvoiceMessaging {
    @Channel("invoices-out")
    Emitter<String> emitter;

    @Incoming("orders")
    void onOrder(String payload) {
        emitter.send(payload);
    }

    @Outgoing("invoices-out")
    String publish() {
        return "invoice";
    }

    @Incoming("notifications")
    void onNotify(String payload) {}
}
