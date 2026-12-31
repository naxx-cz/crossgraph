package com.example.catalog

import org.springframework.cloud.openfeign.FeignClient
import org.springframework.web.bind.annotation.GetMapping
import org.springframework.web.bind.annotation.PathVariable
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.RestController

@RestController
@RequestMapping("\${api.prefix}/kotlin-items")
class CatalogKotlinController {
    @GetMapping("/open")
    fun list(): List<String> = listOf("ok")
}

@FeignClient(name = "inventory-service", path = "\${api.prefix}/inventory")
interface CatalogKotlinClient {
    @GetMapping(path = ["/{sku}", "/legacy/{sku}"])
    fun get(@PathVariable sku: String): String
}
