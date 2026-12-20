"""Orchestrate NoSQL, cache, and object-storage extractors."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.datastores.elasticsearch import extract_elasticsearch
from crossgraph.extract.datastores.mongo import extract_mongo
from crossgraph.extract.datastores.redis import extract_redis
from crossgraph.extract.datastores.s3 import extract_s3

CODE_LANGUAGES = {"java", "kotlin", "python", "go", "javascript", "typescript", "tsx", "csharp"}


def extract_datastores(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in CODE_LANGUAGES:
        return result
    result.extend(extract_redis(ctx))
    result.extend(extract_mongo(ctx))
    result.extend(extract_elasticsearch(ctx))
    result.extend(extract_s3(ctx))
    return result
