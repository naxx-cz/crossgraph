package com.example.helidonmp;

import io.helidon.microprofile.server.Server;
import jakarta.ws.rs.GET;
import jakarta.ws.rs.Path;

@Path("/hmp/notify")
public class NotifyResource {
    @GET
    public String ping() {
        return "ok";
    }
}
