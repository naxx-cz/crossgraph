package com.example.streams;

import org.springframework.cloud.stream.function.StreamBridge;
import org.springframework.stereotype.Component;

@Component
public class OrderBridge {
    private final StreamBridge streamBridge;

    public OrderBridge(StreamBridge streamBridge) {
        this.streamBridge = streamBridge;
    }

    public void publish(String payload) {
        streamBridge.send("orderEvents-out-0", payload);
        streamBridge.send("audit-events", payload);
    }
}
