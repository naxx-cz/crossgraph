package com.example.vertx;

import io.vertx.core.http.HttpMethod;
import io.vertx.ext.web.Router;
import io.vertx.ext.web.client.WebClient;

public class EdgeVerticle {
    public void start(Router router, WebClient webClient) {
        router.get("/vertx/edge").handler(ctx -> ctx.response().end("ok"));
        router.post("/vertx/edge").handler(ctx -> ctx.response().end("created"));
        router.route(HttpMethod.PUT, "/vertx/edge/{id}").handler(ctx -> ctx.response().end("updated"));
        router.delete("/vertx/edge/{id}").handler(ctx -> ctx.response().end("deleted"));
        webClient.get("/mn/orders").send();
        webClient.post("/mn/orders").send();
        webClient.requestAbs(HttpMethod.GET, "http://micronaut/mn/orders").send();
    }
}
