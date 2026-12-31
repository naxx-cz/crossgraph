package com.example.inventory;

import org.springframework.amqp.rabbit.annotation.Exchange;
import org.springframework.amqp.rabbit.annotation.QueueBinding;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.jms.annotation.JmsListener;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;

@Component
public class InventoryListeners {
    @KafkaListener(topics = "${app.topic}")
    public void onOrder(String payload) {}

    @JmsListener(destination = "${app.jms}")
    public void onJms(String payload) {}

    @RabbitListener(
            bindings =
                    @QueueBinding(
                            value = @org.springframework.amqp.rabbit.annotation.Queue("${app.queue}"),
                            exchange = @Exchange("orders.exchange"),
                            key = "order.created"))
    public void onRabbit(String payload) {}
}
