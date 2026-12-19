from fastapi import FastAPI
from sqlalchemy import text

from app.db import engine
from app.messaging import start_consumers

app = FastAPI()


@app.get("/api/inventory/{sku}")
def get_inventory(sku: str) -> dict[str, object]:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT sku, qty FROM inventory WHERE sku = :sku"),
            {"sku": sku},
        ).mappings().first()
        connection.execute(
            text("SELECT id, sku, qty FROM orders WHERE sku = :sku"),
            {"sku": sku},
        )
    start_consumers()
    return dict(row or {"sku": sku, "qty": 0})


@app.post("/api/inventory/{sku}")
def reserve_inventory(sku: str) -> dict[str, str]:
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE inventory SET qty = qty - 1 WHERE sku = :sku"),
            {"sku": sku},
        )
    return {"status": "reserved", "sku": sku}
