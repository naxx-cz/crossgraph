from flask import Blueprint, Flask

app = Flask(__name__)
bp = Blueprint("orders", __name__, url_prefix="/orders")


@bp.route("/", methods=["GET", "POST"])
def orders() -> dict[str, str]:
    return {"ok": "true"}


@bp.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@bp.post("/submit")
def submit() -> dict[str, str]:
    return {"status": "submitted"}


@bp.put("/<order_id>")
def replace_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


@bp.patch("/<order_id>")
def patch_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


@bp.delete("/<order_id>")
def delete_order(order_id: str) -> dict[str, str]:
    return {"id": order_id}


app.register_blueprint(bp, url_prefix="/api")


@app.route("/ready", methods=["GET"])
def ready() -> dict[str, str]:
    return {"status": "ready"}
