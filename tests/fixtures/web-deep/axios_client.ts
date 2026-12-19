import axios from "axios";
import { API_BASE } from "./api_config";

const api = axios.create({ baseURL: API_BASE });

export async function listOrders() {
  const response = await api.get("/orders");
  return response.data;
}

export async function createOrder(order: unknown) {
  const response = await axios.post("/api/orders", order);
  return response.data;
}

export async function getOrder(id: string) {
  const response = await api.get(`/orders/${id}`);
  return response.data;
}
