package com.example.orders;

import org.camunda.bpm.client.spring.annotation.ExternalTaskSubscription;
import org.springframework.stereotype.Component;

@Component
public class InventoryReserveWorker {
    @ExternalTaskSubscription("inventory-reserve")
    public void handle() {
    }
}
