package com.example.jakarta;

import jakarta.annotation.Resource;
import jakarta.jms.JMSContext;
import jakarta.jms.Queue;

public class OrderProducer {
    @Resource(lookup = "orders.queue")
    private Queue ordersQueue;

    @Resource
    private JMSContext context;

    public void publish(String payload) {
        context.createProducer().send(ordersQueue, payload);
    }
}
