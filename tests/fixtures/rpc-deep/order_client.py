import grpc
import orders_pb2_grpc


def fetch(channel, order_id: str):
    stub = orders_pb2_grpc.OrderServiceStub(channel)
    return stub.GetOrder(order_id)
