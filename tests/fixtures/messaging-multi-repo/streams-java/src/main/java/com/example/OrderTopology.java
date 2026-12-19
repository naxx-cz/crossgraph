package com.example;

import org.apache.kafka.streams.StreamsBuilder;
import org.apache.kafka.streams.kstream.KStream;
import org.springframework.cloud.stream.function.StreamBridge;

public class OrderTopology {
    private final StreamBridge streamBridge;

    public OrderTopology(StreamBridge streamBridge) {
        this.streamBridge = streamBridge;
    }

    public void build(StreamsBuilder builder) {
        KStream<String, String> raw = builder.stream("orders.raw");
        raw.to("order-events");
        streamBridge.send("orderEvents-out-0", "payload");
        streamBridge.send("notify-out-0", "payload");
    }
}
