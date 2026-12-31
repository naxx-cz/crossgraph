package com.example.catalog;

import java.util.List;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping(
        path = {"${api.prefix}/items", "/legacy/items"},
        produces = "application/json")
public class CatalogController {
    static final String BY_ID = "/{id}";

    @GetMapping
    public List<String> list() {
        return List.of();
    }

    @GetMapping(path = BY_ID)
    public String get(@PathVariable String id) {
        return id;
    }

    @PostMapping
    public String create() {
        return "ok";
    }

    @PutMapping("/{id}")
    public String replace(@PathVariable String id) {
        return id;
    }

    @PatchMapping("/{id}")
    public String patch(@PathVariable String id) {
        return id;
    }

    @DeleteMapping("/{id}")
    public void delete(@PathVariable String id) {}

    @RequestMapping(path = "/search", method = {RequestMethod.GET, RequestMethod.POST})
    public List<String> search() {
        return List.of();
    }
}
