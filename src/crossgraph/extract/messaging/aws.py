"""AWS SQS and SNS extraction across Python, Java, JS/TS, and Go."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import add_sns, add_sqs, line_of
from crossgraph.ids import file_id

SQS_LISTENER = re.compile(
    r"""@SqsListener\s*\(\s*(?:(?:value|queueNames)\s*=\s*)?(?:\{\s*)?[\"'](?P<queue>[^\"']+)[\"']""",
)
QUEUE_URL = re.compile(
    r"""(?:QueueUrl|queueUrl|queue_url)\s*(?:[:=]|\()\s*(?:aws\.String\s*\(\s*)?[\"'`](?P<queue>[^\"'`]+)[\"'`]""",
)
TOPIC_ARN = re.compile(
    r"""(?:TopicArn|topicArn|topic_arn)\s*(?:[:=]|\()\s*(?:aws\.String\s*\(\s*)?[\"'`](?P<topic>[^\"'`]+)[\"'`]""",
)
PUBLISH_HINT = re.compile(
    r"""sns\.publish|\.publish\s*\(|PublishCommand|PublishInput|PublishRequest|snsClient""",
)
AWS_HINT = re.compile(
    r"""boto3|botocore|amazonaws|aws-sdk|SqsListener|SendMessage|TopicArn|QueueUrl|software\.amazon""",
)


def extract_aws_messaging(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if not AWS_HINT.search(source) and "@SqsListener" not in source:
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    extra = {"client": "aws"}
    for match in SQS_LISTENER.finditer(source):
        add_sqs(
            result,
            owner,
            match.group("queue"),
            "consume",
            line_of(source, match.start()),
            extra={**extra, "framework": "spring-cloud-aws"},
        )
    publishing = bool(PUBLISH_HINT.search(source))
    for match in QUEUE_URL.finditer(source):
        line = line_of(source, match.start())
        role = _sqs_role(source, match.start())
        add_sqs(result, owner, match.group("queue"), role, line, extra)
    if publishing or "sns" in source.lower() or "TopicArn" in source or "topicArn" in source:
        for match in TOPIC_ARN.finditer(source):
            add_sns(result, owner, match.group("topic"), line_of(source, match.start()), extra)
    return result


def _sqs_role(source: str, index: int) -> str:
    prefix = source[max(0, index - 220) : index].lower()
    receive_at = max(prefix.rfind("receive"), prefix.rfind("listener"), prefix.rfind("consumer"))
    send_at = max(prefix.rfind("send"), prefix.rfind("producer"))
    if receive_at > send_at:
        return "consume"
    return "produce"
