package com.example.catalog;

import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;

@FeignClient(name = "inventory-service", url = "${catalog.url}", path = "${inventory.base}")
public interface CatalogClient {
    @GetMapping("/{sku}")
    String get(@PathVariable String sku);

    @PostMapping
    String create();

    @RequestMapping(method = RequestMethod.DELETE, path = "/{sku}")
    void delete(@PathVariable String sku);
}
