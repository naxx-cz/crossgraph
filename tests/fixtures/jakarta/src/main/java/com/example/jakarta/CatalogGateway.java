package com.example.jakarta;

import jakarta.ws.rs.client.ClientBuilder;

public class CatalogGateway {
    public String fetch(String id) {
        return ClientBuilder.newClient()
                .target("http://catalog:8080")
                .path("/api/items")
                .path(id)
                .request()
                .get(String.class);
    }
}
