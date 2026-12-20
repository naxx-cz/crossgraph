package com.example.orders;

import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

@Component
public class OrderCache {
    private final StringRedisTemplate redisTemplate;

    public OrderCache(StringRedisTemplate redisTemplate) {
        this.redisTemplate = redisTemplate;
    }

    public void remember(String sku) {
        redisTemplate.opsForValue().set("order:" + sku, sku);
    }
}
