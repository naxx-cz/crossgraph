package com.example.orders;

import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface OrderRepository extends JpaRepository<Order, Long> {
    @Query(value = "SELECT * FROM orders WHERE sku = :sku", nativeQuery = true)
    List<Order> findBySku(String sku);

    @Query(value = "INSERT INTO orders (id, sku, qty) VALUES (:id, :sku, :qty)", nativeQuery = true)
    void insertOrder(Long id, String sku, int qty);
}
