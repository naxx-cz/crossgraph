export async function pingOrder() {
  const response = await fetch(`${process.env.ORDER_SERVICE_URL}/api/health`);
  return response.json();
}

export async function pingInventory() {
  const response = await fetch(`${process.env.INVENTORY_URL}/api/health`);
  return response.json();
}

export async function loadOrders() {
  const response = await fetch(`${process.env.ORDER_SERVICE_URL}/api/orders`);
  return response.json();
}

export async function loadInventory(sku: string) {
  const response = await fetch(`${process.env.INVENTORY_URL}/api/inventory/${sku}`);
  return response.json();
}
