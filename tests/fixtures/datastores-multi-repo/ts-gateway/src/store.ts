import { Client } from "@elastic/elasticsearch";
import Redis from "ioredis";
import mongoose from "mongoose";

const redis = new Redis();
const es = new Client({ node: "http://localhost:9200" });
const schema = new mongoose.Schema({ orderId: String }, { collection: "policies" });
mongoose.model("Policy", schema, "policies");

export async function readOrder(id: string) {
  const cached = await redis.get(`order:${id}`);
  await redis.subscribe("order-events");
  const policy = await mongoose.connection.collection("policies");
  const hits = await es.search({ index: "orders-index", query: { match_all: {} } });
  return { cached, policy, hits };
}

export async function writeOrder(id: string, payload: string) {
  await redis.set(`order:${id}`, payload);
  await redis.publish("order-events", payload);
}
