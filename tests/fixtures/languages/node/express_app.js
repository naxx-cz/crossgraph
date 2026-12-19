const express = require("express");
const app = express();

app.get("/api/express/orders", (_req, res) => {
  res.json([]);
});

app.post("/api/express/orders", (_req, res) => {
  res.status(201).json({ ok: true });
});
