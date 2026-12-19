const { Kafka } = require("kafkajs");

async function run() {
  const kafka = new Kafka({ brokers: ["kafka:9092"] });
  const producer = kafka.producer();
  const consumer = kafka.consumer({ groupId: "node" });
  await producer.send({ topic: "js-orders", messages: [{ value: "payload" }] });
  await consumer.subscribe({ topic: "js-orders" });
  await consumer.subscribe({ topics: ["js-audit"] });
}
