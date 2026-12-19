package com.example.gateway;

import net.devh.boot.grpc.client.inject.GrpcClient;

public class OrderGrpcClient {
  @GrpcClient("orders")
  private OrderServiceGrpc.OrderServiceBlockingStub orderStub;

  public Order fetch(String id) {
    OrderServiceGrpc.OrderServiceBlockingStub stub = OrderServiceGrpc.newBlockingStub(channel);
    stub.getOrder(GetOrderRequest.newBuilder().setId(id).build());
    return orderStub.getOrder(GetOrderRequest.newBuilder().setId(id).build());
  }
}
