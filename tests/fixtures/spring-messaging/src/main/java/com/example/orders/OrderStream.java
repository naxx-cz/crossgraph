package com.example.orders;

import java.util.function.Consumer;
import org.springframework.cloud.stream.annotation.StreamListener;
import org.springframework.context.annotation.Bean;
import org.springframework.stereotype.Component;

@Component
public class OrderStream {
    @Bean
    public Consumer<String> orderEvents() {
        return payload -> {};
    }

    @StreamListener("orderEvents-in-0")
    public void legacy(String payload) {}
}
