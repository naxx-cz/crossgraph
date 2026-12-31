package com.example.orders;

import io.micronaut.http.annotation.Client;
import io.micronaut.http.annotation.Get;

@Client(id = "catalog")
public interface CatalogClient {
    @Get("/api/items/{id}")
    String get(String id);
}
