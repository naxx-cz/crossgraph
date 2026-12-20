package com.example.client;

import com.example.orders.avro.OrderEvent;
import org.springframework.kafka.annotation.KafkaListener;

public class OrderEventConsumer {
    @KafkaListener(topics = "order-events")
    public void onOrder(OrderEvent event) {
        System.out.println(event);
    }
}
