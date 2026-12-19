package com.example.kotlinmn

import io.micronaut.http.annotation.Controller
import io.micronaut.http.annotation.Get

@Controller("/mn/kotlin-orders")
class MicronautOrders {
    @Get("/open")
    fun list(): List<String> = listOf("ok")
}
