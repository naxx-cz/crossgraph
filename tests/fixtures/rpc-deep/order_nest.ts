import { Controller } from "@nestjs/common";
import { GrpcMethod, GrpcStreamMethod, Client, Transport, ClientGrpc } from "@nestjs/microservices";

@Controller()
export class OrderNestController {
  @GrpcMethod("OrderService", "GetOrder")
  getOrder(data: { id: string }) {
    return { id: data.id };
  }

  @GrpcStreamMethod("OrderService", "WatchOrders")
  watchOrders() {
    return [];
  }
}

export class OrderNestClient {
  @Client({ transport: Transport.GRPC, options: { package: "orders.v1" } })
  client: ClientGrpc;

  private orders: { getOrder: (input: { id: string }) => unknown };

  onModuleInit() {
    this.orders = this.client.getService("OrderService");
    this.orders.getOrder({ id: "1" });
  }
}
