package com.example.helidonmp;

import org.eclipse.microprofile.reactive.messaging.Incoming;

public class NotifyMessaging {
    @Incoming("invoice-events")
    void onInvoice(String payload) {}
}
