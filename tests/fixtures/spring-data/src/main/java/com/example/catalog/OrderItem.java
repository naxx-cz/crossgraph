package com.example.catalog;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.JoinTable;
import jakarta.persistence.SecondaryTable;
import jakarta.persistence.Table;

@Entity
@Table(schema = "sales")
@SecondaryTable(name = "order_item_details")
public class OrderItem {
    @Id
    private Long id;

    @JoinTable(name = "order_item_tags")
    private java.util.Set<String> tags;
}
