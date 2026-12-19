const API_BASE = "/api";

export async function loadOrders() {
  const response = await fetch(`${API_BASE}/orders`);
  return response.json();
}

export async function saveOrder(order: unknown) {
  const response = await fetch(`${API_BASE}/orders`, { method: "POST" });
  return response.json();
}

export async function loadOrder(id: string) {
  const response = await ky.get(`${API_BASE}/orders/${id}`);
  return response.json();
}

export async function loadInventory(sku: string) {
  return ofetch(`${API_BASE}/inventory/${sku}`);
}

export async function ping() {
  return $fetch("/api/health", { method: "GET" });
}
