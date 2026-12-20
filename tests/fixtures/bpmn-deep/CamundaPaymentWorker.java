package com.example.camunda;

import org.camunda.bpm.client.spring.annotation.ExternalTaskSubscription;
import org.camunda.bpm.client.ExternalTaskClient;
import org.springframework.stereotype.Component;

@Component
public class CamundaPaymentWorker {
    @ExternalTaskSubscription("payment-charge")
    public void handle() {
    }

    public void startClient(ExternalTaskClient externalTaskClient) {
        externalTaskClient.subscribe("inventory-reserve");
    }
}
