package com.example.orders;

import org.springframework.kafka.annotation.KafkaHandler;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.annotation.TopicPartition;
import org.springframework.stereotype.Component;

@Component
@KafkaListener(topics = "${app.topic}")
public class OrderConsumers {
    @KafkaHandler
    public void onCreated(String payload) {}

    @KafkaListener(topics = {"orders.created", "orders.retry"})
    public void onAny(String payload) {}

    @KafkaListener(topicPattern = "orders\\..*")
    public void onPattern(String payload) {}

    @KafkaListener(topicPartitions = @TopicPartition(topic = "orders.created", partitions = {"0"}))
    public void onPartition(String payload) {}
}
