import axios from "axios";

export const api = axios.create({ baseURL: "/api" });

export async function listOrders() {
  const response = await api.get("/orders");
  return response.data;
}

export async function createOrder(order: unknown) {
  const response = await fetch("/api/orders", { method: "POST" });
  return response.json();
}
