const { connect } = require("nats");

async function run() {
  const nc = await connect({ servers: "nats://nats:4222" });
  nc.publish("orders.created", "x");
  await nc.request("orders.created", "x");
  nc.subscribe("orders.created");
  const js = nc.jetstream();
  await js.publish("orders.created", "x");
  await js.subscribe("orders.created");
}
