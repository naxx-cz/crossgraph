package com.example.jakarta;

import javax.ws.rs.GET;
import javax.ws.rs.Path;

@Path("/legacy")
public class LegacyResource {
    @GET
    public String ping() {
        return "ok";
    }
}
