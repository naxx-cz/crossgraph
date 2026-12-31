package com.example.orders;

import org.springframework.jms.annotation.JmsListener;
import org.springframework.stereotype.Component;

@Component
public class OrderJmsListener {
    @JmsListener(destination = "${app.jms}")
    public void onMessage(String payload) {}
}
