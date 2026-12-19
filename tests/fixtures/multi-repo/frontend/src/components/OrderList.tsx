import React, { useEffect, useState } from "react";
import { listOrders, type Order } from "../api/orders";

export function OrderList() {
  const [orders, setOrders] = useState<Order[]>([]);

  useEffect(() => {
    listOrders().then(setOrders);
  }, []);

  return (
    <ul>
      {orders.map((order) => (
        <li key={order.id}>
          {order.sku} x {order.qty}
        </li>
      ))}
    </ul>
  );
}
