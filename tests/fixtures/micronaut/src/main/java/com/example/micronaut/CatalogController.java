package com.example.micronaut;

import io.micronaut.http.annotation.Controller;
import io.micronaut.http.annotation.Get;
import io.micronaut.http.annotation.Post;

@Controller("${api.prefix}/items")
public class CatalogController {
    @Get(uris = {"/", "/all"})
    public String list() {
        return "ok";
    }

    @Get(uri = "/{id}")
    public String get(String id) {
        return id;
    }

    @Post
    public String create() {
        return "created";
    }
}
