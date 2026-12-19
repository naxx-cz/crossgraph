import axios from "axios";

export interface Order {
  id: string;
  sku: string;
  qty: number;
}

export async function listOrders(): Promise<Order[]> {
  const response = await axios.get("/api/orders");
  return response.data;
}

export async function createOrder(order: Omit<Order, "id">): Promise<Order> {
  const response = await axios.post("/api/orders", order);
  return response.data;
}

export async function getOrder(id: string): Promise<Order> {
  const response = await fetch(`/api/orders/${id}`);
  return response.json();
}
