package com.example.quarkus;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.POST;
import jakarta.ws.rs.Path;
import jakarta.ws.rs.PathParam;
import java.util.List;

@Path("/qx/invoices")
public class InvoiceResource {
    @GET
    public List<String> list() {
        return List.of("qx-1");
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
