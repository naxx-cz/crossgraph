package com.example.streams;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerRecord;

public class NativeKafka {
    public void produce(KafkaProducer<String, String> producer) {
        producer.send(new ProducerRecord<>("native-orders", "payload"));
    }

    public void consume(KafkaConsumer<String, String> consumer) {
        consumer.subscribe(List.of("native-orders"));
        consumer.subscribe(Arrays.asList("native-audit"));
        consumer.subscribe(Collections.singleton("native-orders"));
    }
}
