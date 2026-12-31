package com.example.catalog;

import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.service.annotation.GetExchange;
import org.springframework.web.service.annotation.HttpExchange;
import org.springframework.web.service.annotation.PostExchange;

@HttpExchange("${api.prefix}/inventory")
public interface InventoryApi {
    @GetExchange("/{sku}")
    String get(@PathVariable String sku);

    @PostExchange
    String create();
}
