package com.example.streams;

import software.amazon.awssdk.services.sns.model.PublishRequest;
import software.amazon.awssdk.services.sqs.model.ReceiveMessageRequest;
import software.amazon.awssdk.services.sqs.model.SendMessageRequest;

public class AwsClients {
    public void flow() {
        SendMessageRequest.builder()
            .queueUrl("https://sqs.us-east-1.amazonaws.com/123456789012/orders-queue")
            .messageBody("x")
            .build();
        ReceiveMessageRequest.builder()
            .queueUrl("https://sqs.us-east-1.amazonaws.com/123456789012/orders-queue")
            .build();
        PublishRequest.builder()
            .topicArn("arn:aws:sns:us-east-1:123456789012:orders-topic")
            .message("x")
            .build();
    }
}
