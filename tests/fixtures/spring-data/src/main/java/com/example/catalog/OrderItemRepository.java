package com.example.catalog;

import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface OrderItemRepository extends JpaRepository<OrderItem, Long> {
    @Query("select i from OrderItem i")
    List<OrderItem> findAllItems();

    @Query(value = "SELECT * FROM sales.order_item WHERE sku = :sku", nativeQuery = true)
    List<OrderItem> findBySku(String sku);
}
