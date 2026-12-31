package com.example.catalog;

import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;

@Component
public class CatalogEvents {
    private final KafkaTemplate<String, String> kafkaTemplate;

    public CatalogEvents(KafkaTemplate<String, String> kafkaTemplate) {
        this.kafkaTemplate = kafkaTemplate;
    }

    public void publish(String payload) {
        kafkaTemplate.send("orders.created", payload);
    }
}
