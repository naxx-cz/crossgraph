package com.example.orders

import org.flowable.dmn.api.DmnDecisionService
import org.springframework.stereotype.Service

@Service
class RiskDecisionClient(private val dmnDecisionService: DmnDecisionService) {
    fun score() {
        dmnDecisionService.createExecuteDecisionBuilder().decisionKey("risk-scoring").execute()
    }
}
