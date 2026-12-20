package com.example.orders;

import org.flowable.dmn.api.DmnDecisionService;

public class RiskDecisionClient {
    private final DmnDecisionService dmnDecisionService;

    public RiskDecisionClient(DmnDecisionService dmnDecisionService) {
        this.dmnDecisionService = dmnDecisionService;
    }

    public void score() {
        dmnDecisionService.createExecuteDecisionBuilder().decisionKey("risk-scoring").execute();
    }
}
