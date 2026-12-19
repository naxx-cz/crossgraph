package com.example.orders;

import org.eclipse.microprofile.graphql.GraphQLApi;
import org.eclipse.microprofile.graphql.Mutation;
import org.eclipse.microprofile.graphql.Query;

@GraphQLApi
public class QuarkusOrderApi {
  @Query
  public Order order(String id) {
    return new Order(id);
  }

  @Mutation
  public Order createOrder(String sku) {
    return new Order(sku);
  }
}
