"""Jakarta REST / JAX-RS extraction used by Quarkus and Helidon MP."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, line_of
from crossgraph.extract.jvm.annotations import (
    annotation_path,
    first_annotation_path,
    iter_annotations,
)
from crossgraph.http_paths import join_http_paths

JAXRS_METHODS = {
    "GET": "GET",
    "POST": "POST",
    "PUT": "PUT",
    "PATCH": "PATCH",
    "DELETE": "DELETE",
    "HEAD": "HEAD",
    "OPTIONS": "OPTIONS",
}
CLIENT_BUILDER = re.compile(
    r"""(?:RestClientBuilder|ClientBuilder)[\s\S]{0,200}?(?:baseUri|uri|target)\s*\(\s*(?:URI\.create\s*\(\s*)?[\"'](?P<url>[^\"']+)[\"']""",
)


def extract_jaxrs_http(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_jaxrs(source):
        return
    class_path = first_annotation_path(source, "Path")
    is_client = "@RegisterRestClient" in source
    framework = "helidon-mp" if "io.helidon" in source else "jaxrs"
    # Method-level @Path annotations after the class-level one.
    path_annotations = [
        (args, start) for name, args, start in iter_annotations(source) if name == "Path"
    ]
    method_paths = path_annotations[1:] if path_annotations else []
    annotations = iter_annotations(source)
    for name, _args, start in annotations:
        method = JAXRS_METHODS.get(name)
        if method is None:
            continue
        method_path = _nearest_method_path(source, start, method_paths)
        full_path = join_http_paths(class_path, method_path)
        line = line_of(source, start)
        if is_client:
            add_client_call(result, ctx, method, full_path, line, "microprofile-rest-client")
        else:
            add_endpoint(result, ctx, method, full_path, line, framework)
    for match in CLIENT_BUILDER.finditer(source):
        add_client_call(
            result,
            ctx,
            "GET",
            match.group("url"),
            line_of(source, match.start()),
            "jaxrs-client",
        )


def _looks_like_jaxrs(source: str) -> bool:
    return (
        "@Path" in source
        or "@RegisterRestClient" in source
        or "jakarta.ws.rs" in source
        or "javax.ws.rs" in source
        or "RestClientBuilder" in source
        or "ClientBuilder" in source
    )


def _nearest_method_path(source: str, method_start: int, method_paths: list[tuple[str, int]]) -> str:
    preceding = [item for item in method_paths if item[1] < method_start]
    if preceding:
        args, start = preceding[-1]
        if _annotations_are_adjacent(source, start, method_start):
            return annotation_path(args)
    following = [item for item in method_paths if item[1] > method_start]
    if following:
        args, start = following[0]
        if _annotations_are_adjacent(source, method_start, start):
            return annotation_path(args)
    return ""


def _annotations_are_adjacent(source: str, first: int, second: int) -> bool:
    between = source[first:second]
    # Allow only whitespace and annotation lines between a verb and its @Path.
    stripped = re.sub(r"@\w+(?:\([^)]*\))?", "", between)
    return stripped.strip() == ""
