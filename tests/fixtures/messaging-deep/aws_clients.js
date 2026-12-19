const { SQSClient, SendMessageCommand, ReceiveMessageCommand } = require("@aws-sdk/client-sqs");
const { SNSClient, PublishCommand } = require("@aws-sdk/client-sns");

async function run() {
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
