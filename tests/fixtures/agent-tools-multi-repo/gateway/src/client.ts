import axios from "axios";

export async function createOrder(payload: { sku: string }): Promise<void> {
  await axios.post("/orders", payload);
}

export async function callMissing(): Promise<void> {
  await axios.get("/missing-endpoint");
}
