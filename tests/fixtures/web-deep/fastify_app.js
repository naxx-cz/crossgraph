const fastify = require("fastify")();

fastify.get("/health", async () => ({ ok: true }));

fastify.route({
  method: "POST",
  url: "/orders",
  handler: async () => ({ ok: true }),
});

fastify.register(
  async function orders(app) {
    app.get("/orders/:id", async () => ({ id: "1" }));
    app.delete("/orders/:id", async () => ({ ok: true }));
  },
  { prefix: "/api" },
);
