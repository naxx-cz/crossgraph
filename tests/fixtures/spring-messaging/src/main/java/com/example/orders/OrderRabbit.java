package com.example.orders;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.rabbit.annotation.Exchange;
import org.springframework.amqp.rabbit.annotation.QueueBinding;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.context.annotation.Bean;
import org.springframework.stereotype.Component;

@Component
public class OrderRabbit {
    private final RabbitTemplate rabbitTemplate;

    public OrderRabbit(RabbitTemplate rabbitTemplate) {
        this.rabbitTemplate = rabbitTemplate;
    }

    @RabbitListener(queues = {"${app.queue}", "orders.audit"})
    public void onQueue(String payload) {}

    @RabbitListener(
            bindings =
                    @QueueBinding(
                            value = @org.springframework.amqp.rabbit.annotation.Queue("orders.bound"),
                            exchange = @Exchange("orders.exchange"),
                            key = "order.created"))
    public void onBinding(String payload) {}

    public void publish(String payload) {
        rabbitTemplate.convertAndSend("orders.exchange", "order.created", payload);
    }

    @Bean
    Queue ordersQueue() {
        return new Queue("orders.queue");
    }

    @Bean
    TopicExchange ordersExchange() {
        return new TopicExchange("orders.exchange");
    }

    @Bean
    Binding ordersBinding() {
        return BindingBuilder.bind(ordersQueue()).to(ordersExchange()).with("order.created");
    }
}
