package com.example.orders;

import org.springframework.graphql.data.method.annotation.MutationMapping;
import org.springframework.graphql.data.method.annotation.QueryMapping;
import org.springframework.graphql.data.method.annotation.SchemaMapping;
import org.springframework.graphql.data.method.annotation.SubscriptionMapping;

public class OrderGraphqlController {
  @QueryMapping
  public Order order(String id) {
    return new Order(id);
  }

  @QueryMapping("orders")
  public java.util.List<Order> listOrders() {
    return java.util.List.of();
  }

  @MutationMapping
  public Order createOrder(String sku) {
    return new Order(sku);
  }

  @SubscriptionMapping
  public Order orderUpdated() {
    return new Order("1");
  }

  @SchemaMapping(typeName = "Query", field = "orderStatus")
  public String status(String id) {
    return "OK";
  }
}
