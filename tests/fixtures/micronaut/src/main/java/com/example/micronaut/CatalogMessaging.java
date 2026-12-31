package com.example.micronaut;

import io.micronaut.configuration.kafka.annotation.KafkaClient;
import io.micronaut.configuration.kafka.annotation.KafkaListener;
import io.micronaut.configuration.kafka.annotation.Topic;
import io.micronaut.rabbitmq.annotation.Binding;
import io.micronaut.rabbitmq.annotation.Queue;
import io.micronaut.rabbitmq.annotation.RabbitClient;
import io.micronaut.rabbitmq.annotation.RabbitListener;

@KafkaListener
class CatalogConsumer {
    @Topic("${app.topic}")
    void receive(String payload) {}
}

@KafkaClient
interface CatalogProducer {
    @Topic("${app.topic}")
    void send(String payload);
}

@RabbitListener
class NotifyConsumer {
    @Queue("mn-notify")
    void receive(String payload) {}
}

@RabbitClient("mn-exchange")
interface NotifyProducer {
    @Binding("item.created")
    void send(String payload);
}
