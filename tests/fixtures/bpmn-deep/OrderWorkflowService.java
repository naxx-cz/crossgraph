package com.example.orders;

import org.flowable.engine.RuntimeService;
import org.springframework.stereotype.Service;

@Service
public class OrderWorkflowService {
    private final RuntimeService runtimeService;

    public OrderWorkflowService(RuntimeService runtimeService) {
        this.runtimeService = runtimeService;
    }

    public void start(String orderId) {
        runtimeService.startProcessInstanceByKey("order-fulfillment", orderId);
        runtimeService.startProcessInstanceByMessage("PaymentConfirmed", orderId);
        runtimeService.correlateMessage("PaymentConfirmed");
        runtimeService.messageEventReceived("PaymentConfirmed", "exec-1");
        runtimeService.signalEventReceived("OrderCancelled");
        runtimeService.createMessageCorrelation("PaymentConfirmed");
    }
}
