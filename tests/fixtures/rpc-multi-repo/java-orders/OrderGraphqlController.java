package com.example.orders;

import org.springframework.graphql.data.method.annotation.MutationMapping;
import org.springframework.graphql.data.method.annotation.QueryMapping;

public class OrderGraphqlController {
  @QueryMapping
  public Order order(String id) {
    return new Order(id);
  }

  @MutationMapping
  public Order createOrder(String sku) {
    return new Order(sku);
  }
}
