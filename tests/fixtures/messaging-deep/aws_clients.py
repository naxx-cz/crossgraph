import boto3

sqs = boto3.client("sqs")
sns = boto3.client("sns")


def aws_flow() -> None:
    sqs.send_message(
        QueueUrl="https://sqs.us-east-1.amazonaws.com/123456789012/orders-queue",
        MessageBody="x",
    )
    sqs.receive_message(
        QueueUrl="https://sqs.us-east-1.amazonaws.com/123456789012/orders-queue",
    )
    sns.publish(
        TopicArn="arn:aws:sns:us-east-1:123456789012:orders-topic",
        Message="x",
    )
