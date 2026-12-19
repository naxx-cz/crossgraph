from fastapi import FastAPI

app = FastAPI()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "order-service"}


@app.get("/api/orders")
def list_orders() -> list[dict[str, str]]:
    return []
