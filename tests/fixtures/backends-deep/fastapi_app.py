from fastapi import APIRouter, FastAPI

app = FastAPI()
router = APIRouter(prefix="/orders")


@router.get("/")
def list_orders() -> list[str]:
    return []


@router.post("/")
def create_order() -> dict[str, str]:
    return {"status": "created"}


@router.get("/{order_id}")
def get_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


@router.put("/{order_id}")
def replace_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


@router.patch("/{order_id}")
def patch_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


@router.delete("/{order_id}")
def delete_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


app.include_router(router, prefix="/api")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
