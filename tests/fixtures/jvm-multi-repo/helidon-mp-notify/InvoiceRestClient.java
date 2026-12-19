package com.example.helidonmp;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;
import org.eclipse.microprofile.rest.client.inject.RegisterRestClient;

@RegisterRestClient(baseUri = "http://billing/qx/invoices")
@Path("/qx/invoices")
public interface InvoiceRestClient {
    @GET
    String list();
}
