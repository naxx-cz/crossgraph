import orders_pb2_grpc


def reserve(channel, order_id: str):
    stub = orders_pb2_grpc.OrderServiceStub(channel)
    return stub.GetOrder(order_id)
