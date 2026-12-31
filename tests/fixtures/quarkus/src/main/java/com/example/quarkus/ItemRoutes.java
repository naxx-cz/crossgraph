package com.example.quarkus;

import io.quarkus.vertx.web.Route;
import io.quarkus.vertx.web.RouteBase;

@RouteBase(path = "/rx")
public class ItemRoutes {
    @Route(path = "/health", methods = Route.HttpMethod.GET)
    public void health() {}
}
