"""Dispatch web framework and HTTP client extractors."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.web.clients import extract_web_clients
from crossgraph.extract.web.express import extract_express
from crossgraph.extract.web.fastify import extract_fastify
from crossgraph.extract.web.hono import extract_hono
from crossgraph.extract.web.nestjs import extract_nestjs
from crossgraph.extract.web.nextjs import extract_nextjs

JS_LANGUAGES = {"javascript", "typescript", "tsx"}


def extract_web(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in JS_LANGUAGES:
        return result
    result.extend(extract_nestjs(ctx))
    result.extend(extract_express(ctx))
    result.extend(extract_fastify(ctx))
    result.extend(extract_hono(ctx))
    result.extend(extract_nextjs(ctx))
    result.extend(extract_web_clients(ctx))
    return result
