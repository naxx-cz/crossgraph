package com.example.orders;

import org.springframework.jms.core.JmsTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;

@Component
public class OrderPublishers {
    static final String TOPIC = "orders.created";
    private final KafkaTemplate<String, String> kafkaTemplate;
    private final JmsTemplate jmsTemplate;

    public OrderPublishers(KafkaTemplate<String, String> kafkaTemplate, JmsTemplate jmsTemplate) {
        this.kafkaTemplate = kafkaTemplate;
        this.jmsTemplate = jmsTemplate;
    }

    public void publish(String payload) {
        kafkaTemplate.send(TOPIC, payload);
        kafkaTemplate.sendDefault(payload);
        jmsTemplate.convertAndSend("orders.jms", payload);
    }
}
