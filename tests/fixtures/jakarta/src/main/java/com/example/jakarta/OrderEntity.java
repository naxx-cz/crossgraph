package com.example.jakarta;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "jakarta_orders")
public class OrderEntity {
    @Id
    private Long id;
}
