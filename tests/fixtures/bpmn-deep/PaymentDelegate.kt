package com.example.orders

import org.flowable.engine.delegate.DelegateExecution
import org.flowable.engine.delegate.JavaDelegate
import org.springframework.stereotype.Component

@Component("kotlinPaymentDelegate")
class KotlinPaymentDelegate : JavaDelegate {
    override fun execute(execution: DelegateExecution) {
        execution.setVariable("kotlin", true)
    }
}
