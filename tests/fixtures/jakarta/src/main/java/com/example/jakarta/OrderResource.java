package com.example.jakarta;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;

@Path("/orders")
public class OrderResource {
    @GET
    public String list() {
        return "ok";
    }

    @Path("/{id}/items")
    public OrderItemResource items() {
        return new OrderItemResource();
    }
}
