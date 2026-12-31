package com.example.jakarta;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;

public class OrderItemResource {
    @GET
    public String list() {
        return "items";
    }

    @GET
    @Path("/{itemId}")
    public String get() {
        return "one";
    }
}
