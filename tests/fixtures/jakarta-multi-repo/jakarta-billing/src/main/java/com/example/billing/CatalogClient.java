package com.example.billing;

import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;
import org.eclipse.microprofile.rest.client.inject.RegisterRestClient;

@RegisterRestClient(configKey = "catalog")
@Path("/api/items")
public interface CatalogClient {
    @GET
    @Path("/{id}")
    String get(String id);
}
