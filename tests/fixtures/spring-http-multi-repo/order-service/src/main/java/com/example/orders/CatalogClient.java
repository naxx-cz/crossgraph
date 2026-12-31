package com.example.orders;

import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;

@FeignClient(name = "catalog-service", url = "${catalog.url}", path = "/svc${api.prefix}/items")
public interface CatalogClient {
    @GetMapping
    String list();

    @GetMapping("/{id}")
    String get(@PathVariable String id);

    @PostMapping
    String create();
}
