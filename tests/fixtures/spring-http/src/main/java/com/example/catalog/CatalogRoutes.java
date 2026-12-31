package com.example.catalog;

import org.springframework.context.annotation.Bean;
import org.springframework.web.reactive.function.server.RouterFunction;
import org.springframework.web.reactive.function.server.RouterFunctions;
import org.springframework.web.reactive.function.server.ServerResponse;

public class CatalogRoutes {
    @Bean
    RouterFunction<ServerResponse> routes() {
        return RouterFunctions.route()
                .GET("/fn/items", request -> ServerResponse.ok().build())
                .POST("/fn/items", request -> ServerResponse.ok().build())
                .path("/fn/admin", builder -> builder.GET("/health", request -> ServerResponse.ok().build()))
                .build();
    }
}
