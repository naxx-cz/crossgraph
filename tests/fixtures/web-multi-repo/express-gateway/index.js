const express = require("express");
const app = express();
const router = express.Router();

router.get("/orders", async (_req, res) => {
  const response = await fetch("http://nest-orders/api/orders");
  res.json(await response.json());
});

app.use("/api/gateway", router);
