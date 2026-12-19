package com.example.streams;

import io.awspring.cloud.sqs.annotation.SqsListener;

public class SqsWorker {
    @SqsListener("orders-queue")
    public void onMessage(String payload) {
    }
}
