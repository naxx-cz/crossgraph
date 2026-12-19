package com.example.orders

import net.devh.boot.grpc.server.service.GrpcService

@GrpcService
class OrderCoroutineService : OrderServiceGrpcKt.OrderServiceCoroutineImplBase() {
  override suspend fun getOrder(request: GetOrderRequest): Order {
    return Order.newBuilder().setId(request.id).build()
  }
}
