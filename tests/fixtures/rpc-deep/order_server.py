import grpc
import orders_pb2_grpc


class OrderServiceServicer(orders_pb2_grpc.OrderServiceServicer):
    def GetOrder(self, request, context):
        return None

    def WatchOrders(self, request, context):
        return None


def serve(server):
    orders_pb2_grpc.add_OrderServiceServicer_to_server(OrderServiceServicer(), server)
