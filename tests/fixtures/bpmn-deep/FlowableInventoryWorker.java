package com.example.orders;

import io.flowable.external.worker.annotation.FlowableExternalWorker;
import org.springframework.stereotype.Component;

@Component
public class FlowableInventoryWorker {
    @FlowableExternalWorker("inventory-reserve")
    public void handle() {
    }
}
