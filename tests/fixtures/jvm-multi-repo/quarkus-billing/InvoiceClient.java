package com.example.quarkus;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;
import org.eclipse.microprofile.rest.client.inject.RegisterRestClient;

@RegisterRestClient(configKey = "invoice-api", baseUri = "http://billing/qx/invoices")
@Path("/qx/invoices")
public interface InvoiceClient {
    @GET
    String list();
}
