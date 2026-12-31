package com.example.orders;

import org.springframework.web.client.RestClient;

public class OrderService {
    private final CatalogClient catalogClient;
    private final RestClient restClient;

    public OrderService(CatalogClient catalogClient, RestClient restClient) {
        this.catalogClient = catalogClient;
        this.restClient = restClient;
    }

    public String load(String id) {
        restClient.get().uri("${catalog.url}/svc/api/items/{id}", id).retrieve();
        return catalogClient.get(id);
    }
}
