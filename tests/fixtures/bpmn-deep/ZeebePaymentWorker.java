package com.example.zeebe;

import io.camunda.zeebe.client.ZeebeClient;
import io.camunda.zeebe.spring.client.annotation.JobWorker;
import io.camunda.zeebe.spring.client.annotation.ZeebeWorker;

public class ZeebePaymentWorker {
    private final ZeebeClient zeebeClient;

    public ZeebePaymentWorker(ZeebeClient zeebeClient) {
        this.zeebeClient = zeebeClient;
    }

    @JobWorker(type = "payment-charge")
    public void charge() {
    }

    @ZeebeWorker(type = "shipping-label")
    public void label() {
    }

    public void start() {
        zeebeClient.newWorker().jobType("payment-charge");
        zeebeClient.newCreateInstanceCommand().bpmnProcessId("payment-settlement");
        zeebeClient.newPublishMessageCommand().messageName("PaymentConfirmed");
        zeebeClient.newEvaluateDecisionCommand().decisionId("risk-scoring");
    }
}
