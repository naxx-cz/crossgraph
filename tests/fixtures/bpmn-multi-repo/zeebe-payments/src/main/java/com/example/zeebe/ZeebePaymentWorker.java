package com.example.zeebe;

import io.camunda.zeebe.client.ZeebeClient;
import io.camunda.zeebe.spring.client.annotation.JobWorker;

public class ZeebePaymentWorker {
    private final ZeebeClient zeebeClient;

    public ZeebePaymentWorker(ZeebeClient zeebeClient) {
        this.zeebeClient = zeebeClient;
    }

    @JobWorker(type = "payment-charge")
    public void charge() {
    }

    public void start() {
        zeebeClient.newCreateInstanceCommand().bpmnProcessId("payment-settlement");
        zeebeClient.newPublishMessageCommand().messageName("PaymentConfirmed");
    }
}
