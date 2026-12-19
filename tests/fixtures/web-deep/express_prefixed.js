const express = require("express");
const app = express();
const router = express.Router();

router.get("/orders", (_req, res) => {
  res.json([]);
});

router.post("/orders", (_req, res) => {
  res.status(201).json({ ok: true });
});

router.get("/orders/:id", (_req, res) => {
  res.json({ id: _req.params.id });
});

app.use("/api", router);

app.get("/health", (_req, res) => {
  res.json({ ok: true });
});
