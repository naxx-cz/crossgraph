package com.example.orders;

import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.jms.core.JmsTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;

@Component
public class OrderPublishers {
    static final String TOPIC = "${app.topic}";
    private final KafkaTemplate<String, String> kafkaTemplate;
    private final JmsTemplate jmsTemplate;
    private final RabbitTemplate rabbitTemplate;

    public OrderPublishers(
            KafkaTemplate<String, String> kafkaTemplate,
            JmsTemplate jmsTemplate,
            RabbitTemplate rabbitTemplate) {
        this.kafkaTemplate = kafkaTemplate;
        this.jmsTemplate = jmsTemplate;
        this.rabbitTemplate = rabbitTemplate;
    }

    public void publish(String payload) {
        kafkaTemplate.send("orders.created", payload);
        jmsTemplate.convertAndSend("orders.jms", payload);
        rabbitTemplate.convertAndSend("orders.exchange", "order.created", payload);
    }
}
