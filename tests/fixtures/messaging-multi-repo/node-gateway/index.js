const amqp = require("amqplib");
const { connect } = require("nats");
const { SQSClient, SendMessageCommand, ReceiveMessageCommand } = require("@aws-sdk/client-sqs");
const { SNSClient, PublishCommand } = require("@aws-sdk/client-sns");

async function rabbit() {
  const connection = await amqp.connect("amqp://rabbitmq");
  const channel = await connection.createChannel();
  await channel.assertExchange("orders.notify", "topic");
  await channel.assertQueue("notify.queue");
  channel.consume("notify.queue", () => {});
}

async function natsFlow() {
  const nc = await connect({ servers: "nats://nats:4222" });
  nc.subscribe("orders.created");
}

async function awsFlow() {
  const sqs = new SQSClient({});
  const sns = new SNSClient({});
  await sqs.send(new SendMessageCommand({
    QueueUrl: "https://sqs.us-east-1.amazonaws.com/123456789012/orders-queue",
    MessageBody: "x",
  }));
  await sqs.send(new ReceiveMessageCommand({
    QueueUrl: "https://sqs.us-east-1.amazonaws.com/123456789012/orders-queue",
  }));
  await sns.send(new PublishCommand({
    TopicArn: "arn:aws:sns:us-east-1:123456789012:orders-topic",
    Message: "x",
  }));
}

module.exports = { rabbit, natsFlow, awsFlow };
