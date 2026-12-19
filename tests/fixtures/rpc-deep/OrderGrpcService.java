package com.example.orders;

import io.grpc.stub.StreamObserver;
import net.devh.boot.grpc.server.service.GrpcService;

@GrpcService
public class OrderGrpcService extends OrderServiceGrpc.OrderServiceImplBase {
  @Override
  public void getOrder(GetOrderRequest request, StreamObserver<Order> observer) {
    observer.onNext(Order.newBuilder().setId(request.getId()).build());
    observer.onCompleted();
  }

  @Override
  public void watchOrders(WatchOrdersRequest request, StreamObserver<Order> observer) {
    observer.onCompleted();
  }
}
