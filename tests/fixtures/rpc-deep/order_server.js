const grpc = require("@grpc/grpc-js");
const { OrderServiceService } = require("./orders_grpc_pb");

function getOrder(call, callback) {
  callback(null, { id: call.request.id });
}

const server = new grpc.Server();
server.addService(OrderServiceService, {
  getOrder,
  watchOrders: getOrder,
});
