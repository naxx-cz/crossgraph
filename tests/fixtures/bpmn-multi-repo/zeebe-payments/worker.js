const { ZBClient } = require("zeebe-node");

const zbc = new ZBClient();

zbc.createWorker({
  taskType: "payment-charge",
  taskHandler: (job) => job.complete(),
});

async function startPayment() {
  await zbc.createProcessInstance({
    bpmnProcessId: "payment-settlement",
    variables: { orderId: "o-1" },
  });
  await zbc.publishMessage({
    name: "PaymentConfirmed",
    correlationKey: "o-1",
  });
}

module.exports = { startPayment };
