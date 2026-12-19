package com.example.orders

import org.springframework.web.bind.annotation.GetMapping
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.RestController

@RestController
@RequestMapping("/api/kotlin-orders")
class OrderController {
    @GetMapping("/open")
    fun list(): List<String> = fetchOrders()
}

interface OrderRepository

fun fetchOrders(): List<String> = listOf("ok")
