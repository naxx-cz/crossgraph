import { OrderServiceClient } from "./orders_grpc_pb";
import { credentials } from "@grpc/grpc-js";

const client = new OrderServiceClient("localhost:50051", credentials.createInsecure());
client.getOrder({ id: "1" }, () => undefined);
