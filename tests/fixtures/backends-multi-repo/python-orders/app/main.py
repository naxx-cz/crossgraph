import httpx
from confluent_kafka import Producer
from fastapi import APIRouter, FastAPI
from sqlalchemy import text

from app.models import Order

app = FastAPI()
router = APIRouter(prefix="/orders")
producer = Producer({"bootstrap.servers": "kafka:9092"})


@router.get("/")
def list_orders() -> list[dict[str, str]]:
    return []


@router.post("/")
def create_order(sku: str) -> dict[str, str]:
    httpx.get(f"http://go-inventory/api/inventory/{sku}")
    producer.produce("order-events", b"created")
    return {"status": "created", "sku": sku}


@router.get("/{order_id}")
def get_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


app.include_router(router, prefix="/api")


def load_order(connection, order_id: str) -> None:
    connection.execute(text("SELECT id, sku FROM orders WHERE id = :id"), {"id": order_id})
    _ = Order
