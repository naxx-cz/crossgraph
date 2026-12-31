package com.example.quarkus;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.POST;
import jakarta.ws.rs.Path;
import jakarta.ws.rs.PathParam;

@Path("${api.prefix}/items")
public class ItemResource {
    @GET
    public String list() {
        return "ok";
    }

    @GET
    @Path("/{id}")
    public String get(@PathParam("id") String id) {
        return id;
    }

    @POST
    public String create() {
        return "created";
    }
}
