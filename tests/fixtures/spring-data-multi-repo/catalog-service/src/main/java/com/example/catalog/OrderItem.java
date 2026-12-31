package com.example.catalog;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;

@Entity
public class OrderItem {
    @Id
    private Long id;
    private String sku;
}
