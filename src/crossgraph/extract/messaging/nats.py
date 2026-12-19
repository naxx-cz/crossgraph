"""NATS and JetStream publish/subscribe extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import add_nats, line_of
from crossgraph.ids import file_id

NATS_CALL = re.compile(
    r"""\.(?P<op>publish|Publish|request|Request|subscribe|Subscribe|queueSubscribe|QueueSubscribe)"""
    r"""\s*\(\s*[\"'`](?P<subject>[^\"'`]+)[\"'`]""",
)
NATS_HINT = re.compile(r"""\bnats\b|jetstream|JetStream|nats\.go|nats-py|nats\.ws|stan\.""", re.I)
PRODUCE_OPS = {"publish", "Publish", "request", "Request"}
CONSUME_OPS = {"subscribe", "Subscribe", "queueSubscribe", "QueueSubscribe"}


def extract_nats(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in {"java", "kotlin", "python", "go", "javascript", "typescript", "tsx"}:
        return result
    source = ctx.source
    if not NATS_HINT.search(source):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    extra = {"client": "nats"}
    for match in NATS_CALL.finditer(source):
        op = match.group("op")
        subject = match.group("subject")
        line = line_of(source, match.start())
        payload = {**extra, "op": op}
        if op in PRODUCE_OPS:
            add_nats(result, owner, subject, "produce", line, payload)
        if op in CONSUME_OPS or op in {"request", "Request"}:
            add_nats(result, owner, subject, "consume", line, payload)
    return result
