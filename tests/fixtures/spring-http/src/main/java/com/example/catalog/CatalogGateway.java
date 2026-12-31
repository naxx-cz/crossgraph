package com.example.catalog;

import org.springframework.http.HttpMethod;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestTemplate;
import org.springframework.web.reactive.function.client.WebClient;

public class CatalogGateway {
    static final String ITEMS = "/svc/api/items";

    public void call(RestTemplate restTemplate, WebClient webClient, RestClient restClient) {
        restTemplate.getForObject(ITEMS + "/{id}", String.class, "sku-1");
        restTemplate.exchange(ITEMS, HttpMethod.POST, null, String.class);
        webClient.put().uri(ITEMS + "/{id}", "sku-1").retrieve();
        webClient.method(HttpMethod.PATCH).uri("/svc/api/items/{id}", "sku-1").retrieve();
        restClient.get().uri("/svc/api/items/{id}", "sku-1").retrieve();
        restClient.delete().uri("/svc/api/items/{id}", "sku-1").retrieve();
    }
}
