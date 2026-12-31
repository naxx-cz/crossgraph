package com.example.catalog;

import org.springframework.data.annotation.Id;
import org.springframework.data.relational.core.mapping.Table;

@Table("order_item_jdbc")
public class OrderItemRecord {
    @Id
    private Long id;
}
