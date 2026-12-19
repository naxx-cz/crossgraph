import os

import httpx
from fastapi import FastAPI

app = FastAPI()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "inventory-service"}


@app.get("/api/inventory/{sku}")
def get_inventory(sku: str) -> dict[str, str]:
    httpx.get(os.environ["ORDER_SERVICE_URL"] + "/api/orders")
    return {"sku": sku}
