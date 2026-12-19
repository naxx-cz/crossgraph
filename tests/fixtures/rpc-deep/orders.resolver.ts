import { Resolver, Query, Mutation, Subscription } from "@nestjs/graphql";

@Resolver("Order")
export class OrdersResolver {
  @Query()
  order() {
    return { id: "1" };
  }

  @Query("orders")
  listOrders() {
    return [];
  }

  @Mutation()
  createOrder() {
    return { id: "1" };
  }

  @Subscription()
  orderUpdated() {
    return { id: "1" };
  }
}
