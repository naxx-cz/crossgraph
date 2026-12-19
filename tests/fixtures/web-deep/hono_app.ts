import { Hono } from "hono";

const app = new Hono();
app.basePath("/api");

app.get("/orders", (c) => c.json([]));
app.post("/orders", (c) => c.json({ ok: true }));
app.get("/orders/:id", (c) => c.json({ id: c.req.param("id") }));
app.patch("/orders/:id", (c) => c.json({ ok: true }));
