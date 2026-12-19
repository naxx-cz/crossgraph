package com.example.inventory;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;
import jakarta.ws.rs.PathParam;

@Path("/api/inventory")
public class InventoryResource {
    @GET
    @Path("/{sku}")
    public String get(@PathParam("sku") String sku) {
        return sku;
    }
}
