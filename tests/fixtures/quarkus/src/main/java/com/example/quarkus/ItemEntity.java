package com.example.quarkus;

import io.quarkus.hibernate.orm.panache.PanacheEntity;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;

@Entity
@Table(name = "qx_items")
public class ItemEntity extends PanacheEntity {
    public String sku;
}
