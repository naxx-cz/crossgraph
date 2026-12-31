package com.example.webxml;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;

@Path("/invoices")
public class InvoiceResource {
    @GET
    public String list() {
        return "ok";
    }
}
