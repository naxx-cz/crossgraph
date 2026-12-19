import aiohttp
import httpx
import requests


def load_order(order_id: str) -> None:
    requests.get(f"http://orders/api/orders/{order_id}")
    requests.post("http://orders/api/orders")
    requests.put("http://orders/api/orders/1")
    requests.patch("http://orders/api/orders/1")
    requests.delete("http://orders/api/orders/1")
    httpx.get("http://inventory/api/inventory/sku-1")
    client = httpx.Client()
    client.get("/api/inventory/sku-1")
    client.post("/api/orders")


async def load_async() -> None:
    async with httpx.AsyncClient() as client:
        await client.get("http://billing/api/billing/1")
    session = aiohttp.ClientSession()
    await session.get("http://inventory/api/inventory/sku-2")
    await session.post("http://orders/api/orders")
