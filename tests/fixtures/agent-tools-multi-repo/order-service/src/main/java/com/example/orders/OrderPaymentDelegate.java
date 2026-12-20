package com.example.orders;

import org.flowable.engine.delegate.DelegateExecution;
import org.flowable.engine.delegate.JavaDelegate;
import org.springframework.stereotype.Component;

@Component("orderPaymentDelegate")
public class OrderPaymentDelegate implements JavaDelegate {
    @Override
    public void execute(DelegateExecution execution) {
        // Charge payment for the order.
    }
}
