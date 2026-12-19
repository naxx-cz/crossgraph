const amqp = require("amqplib");

async function run() {
  const connection = await amqp.connect("amqp://rabbitmq");
  const channel = await connection.createChannel();
  await channel.assertExchange("notify.exchange", "topic");
  await channel.assertQueue("notify.queue");
  channel.publish("notify.exchange", "order.created", Buffer.from("x"));
  channel.sendToQueue("notify.queue", Buffer.from("x"));
  channel.consume("notify.queue", () => {});
}
