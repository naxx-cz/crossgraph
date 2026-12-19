package com.example.orders;

import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Component;

@Component
public class OrderNotifications {
    private final RabbitTemplate rabbitTemplate;

    public OrderNotifications(RabbitTemplate rabbitTemplate) {
        this.rabbitTemplate = rabbitTemplate;
    }

    public void notifyCreated(Order order) {
        rabbitTemplate.convertAndSend("orders.exchange", "order.created", order.getSku());
    }
}
