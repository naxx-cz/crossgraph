"""AWS S3 / object-storage extractors for Java, Kotlin, Python, JS/TS, Go, and C#."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.datastores.emit import add_s3, line_of
from crossgraph.extract.datastores.keys import collect_string_bindings, resolve_key_expr
from crossgraph.ids import file_id

S3_HINT = re.compile(
    r"""\bs3\b|S3Client|AmazonS3|boto3|PutObject|GetObject|DeleteObject|upload_file|download_file|BucketName|software\.amazon\.awssdk\.services\.s3|@aws-sdk/client-s3|aws-sdk-go.*s3""",
    re.IGNORECASE,
)

BUCKET_VALUE = re.compile(
    r"""(?:BucketName|Bucket|bucket)\s*(?:=|:|\()\s*(?:aws\.String\s*\(\s*)?(?P<expr>(?:\"[^\"]+\"|'[^']+'|`[^`]+`|[A-Za-z_][\w.]*))""",
)

WRITE_HINTS = (
    "putobject",
    "put_object",
    "deleteobject",
    "delete_object",
    "upload_file",
    "uploadfile",
    "upload_fileobj",
    "copyobject",
    "copy_object",
    "createbucket",
    "create_bucket",
)
READ_HINTS = (
    "getobject",
    "get_object",
    "download_file",
    "downloadfile",
    "download_fileobj",
    "headobject",
    "head_object",
    "listobjects",
    "list_objects",
    "selectobject",
)


def extract_s3(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if not S3_HINT.search(source):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    bindings = collect_string_bindings(source)
    extra = {"store": "s3"}
    for match in BUCKET_VALUE.finditer(source):
        bucket = resolve_key_expr(match.group("expr"), bindings=bindings)
        if not bucket:
            continue
        role = _bucket_role(source, match.start())
        add_s3(
            result,
            owner,
            bucket,
            role,
            line_of(source, match.start()),
            extra=extra,
        )
    return result


def _bucket_role(source: str, index: int) -> str:
    # Prefer the command that owns this Bucket field, which appears before it.
    prefix = source[max(0, index - 240) : index].lower()
    write_at = max((prefix.rfind(token) for token in WRITE_HINTS), default=-1)
    read_at = max((prefix.rfind(token) for token in READ_HINTS), default=-1)
    if write_at > read_at:
        return "write"
    if read_at >= 0:
        return "read"
    suffix = source[index : index + 40].lower()
    if any(token in suffix for token in WRITE_HINTS):
        return "write"
    return "read"
