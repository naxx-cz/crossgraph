package com.example.micronaut;

import io.micronaut.http.annotation.Client;
import io.micronaut.http.annotation.Get;

@Client(id = "catalog")
public interface CatalogClient {
    @Get("/items/{id}")
    String get(String id);
}
