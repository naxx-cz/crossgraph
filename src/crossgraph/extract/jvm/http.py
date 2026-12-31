"""Dispatch JVM HTTP extractors for Java and Kotlin sources."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.jvm.helidon_se import extract_helidon_se
from crossgraph.extract.jvm.javalin import extract_javalin
from crossgraph.extract.jvm.jaxrs import extract_jaxrs_http
from crossgraph.extract.jvm.ktor import extract_ktor
from crossgraph.extract.jvm.micronaut import extract_micronaut_http
from crossgraph.extract.jvm.servlet import extract_servlet_http
from crossgraph.extract.jvm.vertx import extract_vertx


def extract_jvm_http(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in {"java", "kotlin"}:
        return result
    extract_micronaut_http(ctx, result)
    extract_jaxrs_http(ctx, result)
    extract_servlet_http(ctx, result)
    extract_helidon_se(ctx, result)
    extract_ktor(ctx, result)
    extract_vertx(ctx, result)
    extract_javalin(ctx, result)
    return result
