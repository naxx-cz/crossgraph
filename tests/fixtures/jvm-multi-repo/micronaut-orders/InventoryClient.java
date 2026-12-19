package com.example.micronaut;

import io.micronaut.http.annotation.Client;
import io.micronaut.http.annotation.Get;
import io.micronaut.http.client.HttpClient;
import io.micronaut.http.HttpRequest;

@Client("/mn/inventory")
public interface InventoryClient {
    @Get("/{sku}")
    String getInventory(String sku);
}

class InventoryHttp {
    private final HttpClient httpClient;

    InventoryHttp(HttpClient httpClient) {
        this.httpClient = httpClient;
    }

    String fetch() {
        httpClient.toBlocking().retrieve(HttpRequest.GET("/mn/inventory/sku-1"));
        return httpClient.toBlocking().retrieve("/mn/inventory/sku-1");
    }
}
