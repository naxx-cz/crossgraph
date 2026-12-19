package com.example.micronaut;

import io.micronaut.http.annotation.Controller;
import io.micronaut.http.annotation.Get;
import io.micronaut.http.annotation.Post;
import io.micronaut.http.annotation.QueryValue;
import java.util.List;

@Controller("/mn/orders")
public class OrderController {
    @Get
    public List<String> list() {
        return List.of("mn-1");
    }

    @Get(uri = "/{id}")
    public String get(String id) {
        return id;
    }

    @Post(value = "/")
    public String create() {
        return "created";
    }

    @Get("/search")
    public String search(@QueryValue String q) {
        return q;
    }
}
