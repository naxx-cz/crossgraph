package com.example.ktor

import io.ktor.client.HttpClient
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.server.application.Application
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import io.ktor.server.routing.route
import io.ktor.server.routing.routing

fun Application.module() {
    routing {
        route("/ktor") {
            get("/orders") { }
            post("/orders") { }
            route("/admin") {
                get("/health") { }
            }
        }
    }
}

suspend fun callOrders(client: HttpClient) {
    client.get("/mn/orders")
    client.post("/mn/orders")
}
