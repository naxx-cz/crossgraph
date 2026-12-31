package com.example.catalog;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;
import jakarta.ws.rs.PathParam;

@Path("/api/items")
public class CatalogResource {
    @GET
    @Path("/{id}")
    public String get(@PathParam("id") String id) {
        return id;
    }
}
