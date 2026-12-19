from flask import Flask

app = Flask(__name__)


@app.route("/health", methods=["GET"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.route("/orders", methods=["POST"])
def create_order() -> dict[str, str]:
    return {"status": "created"}
