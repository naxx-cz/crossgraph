"""Micronaut HTTP server and client extraction."""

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

MICRONAUT_METHODS = {
    "Get": "GET",
    "Post": "POST",
    "Put": "PUT",
    "Patch": "PATCH",
    "Delete": "DELETE",
    "Head": "HEAD",
    "Options": "OPTIONS",
}
HTTP_CLIENT_CALL = re.compile(
    r"""(?:httpClient|HttpClient|client)\s*\.\s*(?:toBlocking\(\)\s*\.\s*)?(?P<verb>exchange|retrieve)\s*\(""",
)
REQUEST_FACTORY = re.compile(
    r"""HttpRequest\s*\.\s*(?P<verb>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s*\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)
STRING_URL = re.compile(r"""[\"']((?:https?://)?/?[A-Za-z0-9_.:${}/{}?-]+)[\"']""")


def extract_micronaut_http(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_micronaut(source):
        return
    prefix = first_annotation_path(source, "Controller", "Client")
    is_client = "@Client" in source
    is_controller = "@Controller" in source
    for name, args, start in iter_annotations(source):
        method = MICRONAUT_METHODS.get(name)
        if method is None:
            continue
        path = join_http_paths(prefix, annotation_path(args))
        line = line_of(source, start)
        if is_client:
            add_client_call(result, ctx, method, path, line, "micronaut-client")
        elif is_controller:
            add_endpoint(result, ctx, method, path, line, "micronaut")
    for match in REQUEST_FACTORY.finditer(source):
        add_client_call(
            result,
            ctx,
            match.group("verb"),
            match.group("url"),
            line_of(source, match.start()),
            "micronaut-httpclient",
        )
    for match in HTTP_CLIENT_CALL.finditer(source):
        window = source[match.end() : match.end() + 240]
        url_match = STRING_URL.search(window)
        request_match = REQUEST_FACTORY.search(window)
        if request_match:
            add_client_call(
                result,
                ctx,
                request_match.group("verb"),
                request_match.group("url"),
                line_of(source, match.start()),
                "micronaut-httpclient",
            )
            continue
        if not url_match:
            continue
        add_client_call(
            result,
            ctx,
            "GET",
            url_match.group(1),
            line_of(source, match.start()),
            "micronaut-httpclient",
        )


def _looks_like_micronaut(source: str) -> bool:
    return (
        "io.micronaut" in source
        or "@Client" in source
        or ("@Controller" in source and any(f"@{name}" in source for name in MICRONAUT_METHODS))
    )
