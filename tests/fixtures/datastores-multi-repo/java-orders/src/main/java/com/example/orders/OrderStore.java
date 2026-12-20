package com.example.orders;

import org.springframework.cache.annotation.Cacheable;
import org.springframework.data.mongodb.core.mapping.Document;
import org.springframework.data.redis.core.StringRedisTemplate;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;

@Document(collection = "policies")
class PolicyDocument {
}

public class OrderStore {
    private final StringRedisTemplate redisTemplate;
    private final S3Client s3Client;

    public OrderStore(StringRedisTemplate redisTemplate, S3Client s3Client) {
        this.redisTemplate = redisTemplate;
        this.s3Client = s3Client;
    }

    @Cacheable("users")
    public String loadUser(String id) {
        return redisTemplate.opsForValue().get("user:" + id);
    }

    public void cacheOrder(String id, String payload) {
        redisTemplate.opsForValue().set("order:" + id, payload);
        redisTemplate.convertAndSend("order-events", payload);
    }

    public void storeInvoice(String key, byte[] pdf) {
        s3Client.putObject(
            PutObjectRequest.builder().bucket("invoice-pdfs").key(key).build(),
            RequestBody.fromBytes(pdf)
        );
    }
}
