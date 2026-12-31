package com.example.orders;

import io.micronaut.configuration.kafka.annotation.KafkaListener;
import io.micronaut.configuration.kafka.annotation.Topic;

@KafkaListener
public class OrderConsumer {
    @Topic("orders.created")
    public void receive(String payload) {}
}
