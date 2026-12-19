package com.example.orders;

import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsData;
import com.netflix.graphql.dgs.DgsMutation;
import com.netflix.graphql.dgs.DgsQuery;

@DgsComponent
public class DgsOrderFetcher {
  @DgsQuery
  public Order order(String id) {
    return new Order(id);
  }

  @DgsMutation
  public Order createOrder(String sku) {
    return new Order(sku);
  }

  @DgsData(parentType = "Query", field = "orderStatus")
  public String orderStatus(String id) {
    return "OK";
  }
}
