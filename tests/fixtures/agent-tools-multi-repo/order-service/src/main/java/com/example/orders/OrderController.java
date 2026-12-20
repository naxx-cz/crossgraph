package com.example.orders;

import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/orders")
public class OrderController {
    private final OrderWorkflowService workflow;
    private final OrderEvents events;
    private final OrderCache cache;

    public OrderController(OrderWorkflowService workflow, OrderEvents events, OrderCache cache) {
        this.workflow = workflow;
        this.events = events;
        this.cache = cache;
    }

    @PostMapping
    public String create(@RequestBody String sku) {
        workflow.start(sku);
        events.publishCreated(sku);
        cache.remember(sku);
        return "accepted";
    }
}
