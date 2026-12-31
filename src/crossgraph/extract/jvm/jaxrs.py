"""Jakarta REST / JAX-RS extraction used by Quarkus, Helidon MP, and Jakarta EE."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, line_of
from crossgraph.extract.jvm.annotations import annotation_path, iter_annotations
from crossgraph.extract.jvm.config import load_application_properties, resolve_placeholders
from crossgraph.extract.jvm.spring import parse_annotation_args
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
APPLICATION_PATH = re.compile(
    r"""@ApplicationPath\s*\(\s*[\"'](?P<path>[^\"']+)[\"']\s*\)""",
)
REACTIVE_ROUTE = re.compile(
    r"""@Route\s*\(\s*(?P<args>[^)]*)\)""",
)
ROUTE_PATH = re.compile(r"""(?:path|value)\s*=\s*[\"']([^\"']+)[\"']""")
ROUTE_METHODS = re.compile(r"""(?:HttpMethod\.)?(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)""")
REGISTER_CLIENT = re.compile(
    r"""@RegisterRestClient\s*(?:\(\s*(?P<args>[^)]*)\))?""",
)


def extract_jaxrs_http(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_jaxrs(source) and not _looks_like_reactive_routes(source):
        return
    properties = load_application_properties(ctx.repo_root)
    if _looks_like_jaxrs(source):
        _extract_jaxrs(ctx, result, properties)
    if _looks_like_reactive_routes(source):
        _extract_reactive_routes(ctx, result, properties)


def jaxrs_operations(source: str) -> list[tuple[str, str, int]]:
    """Return (method, method_path, start) for JAX-RS resource or client methods."""
    path_annotations = [
        (args, start) for name, args, start in iter_annotations(source) if name == "Path"
    ]
    class_path_start = path_annotations[0][1] if path_annotations else None
    method_paths = [
        item for item in path_annotations if class_path_start is None or item[1] != class_path_start
    ]
    operations: list[tuple[str, str, int]] = []
    for name, _args, start in iter_annotations(source):
        method = JAXRS_METHODS.get(name)
        if method is None:
            continue
        operations.append((method, _nearest_method_path(source, start, method_paths), start))
    return operations


def jaxrs_class_path(source: str) -> str:
    for name, args, _start in iter_annotations(source):
        if name == "Path":
            return annotation_path(args)
    return ""


def quarkus_http_prefix(repo_root: Path, properties: dict[str, str]) -> str:
    parts = [
        properties.get("quarkus.http.root-path", ""),
        properties.get("quarkus.rest.path", "") or properties.get("quarkus.resteasy.path", ""),
        load_application_path(repo_root),
    ]
    prefix = ""
    for part in parts:
        if part:
            prefix = join_http_paths(prefix, part) if prefix else part
    return prefix


@lru_cache(maxsize=32)
def load_application_path(repo_root: Path) -> str:
    if not repo_root.exists():
        return ""
    for path in repo_root.rglob("*"):
        if path.suffix.lower() not in {".java", ".kt"} or not path.is_file():
            continue
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = APPLICATION_PATH.search(source)
        if match:
            return match.group("path")
    return ""


def _extract_jaxrs(ctx: FileContext, result: Extraction, properties: dict[str, str]) -> None:
    source = ctx.source
    class_path = resolve_placeholders(jaxrs_class_path(source), properties)
    is_client = "@RegisterRestClient" in source
    framework = "helidon-mp" if "io.helidon" in source else "jaxrs"
    prefix = "" if is_client else quarkus_http_prefix(ctx.repo_root, properties)
    client_base, configured = _rest_client_base(source, properties) if is_client else ("", False)
    for method, method_path, start in jaxrs_operations(source):
        resolved_method_path = resolve_placeholders(method_path, properties)
        full_path = join_http_paths(class_path, resolved_method_path)
        if prefix:
            full_path = join_http_paths(prefix, full_path)
        line = line_of(source, start)
        if is_client:
            client_path = full_path
            if client_base and (configured or not class_path or class_path == "/"):
                client_path = _join_client_url(client_base, full_path)
            add_client_call(
                result,
                ctx,
                method,
                client_path,
                line,
                "microprofile-rest-client",
            )
        else:
            add_endpoint(result, ctx, method, full_path, line, framework)
    for match in CLIENT_BUILDER.finditer(source):
        add_client_call(
            result,
            ctx,
            "GET",
            resolve_placeholders(match.group("url"), properties),
            line_of(source, match.start()),
            "jaxrs-client",
        )


def _extract_reactive_routes(
    ctx: FileContext, result: Extraction, properties: dict[str, str]
) -> None:
    source = ctx.source
    base = ""
    base_match = re.search(r"""@RouteBase\s*\(\s*(?P<args>[^)]*)\)""", source)
    if base_match:
        path_match = ROUTE_PATH.search(base_match.group("args"))
        if path_match:
            base = resolve_placeholders(path_match.group(1), properties)
    prefix = quarkus_http_prefix(ctx.repo_root, properties)
    for match in REACTIVE_ROUTE.finditer(source):
        args = match.group("args")
        path_match = ROUTE_PATH.search(args)
        path = resolve_placeholders(path_match.group(1), properties) if path_match else "/"
        methods = ROUTE_METHODS.findall(args) or ["GET"]
        full = join_http_paths(base, path)
        if prefix:
            full = join_http_paths(prefix, full)
        line = line_of(source, match.start())
        for method in methods:
            add_endpoint(result, ctx, method, full, line, "quarkus-reactive-routes")


def _rest_client_base(source: str, properties: dict[str, str]) -> tuple[str, bool]:
    match = REGISTER_CLIENT.search(source)
    if not match:
        return "", False
    parsed = parse_annotation_args(match.group("args") or "")
    config_key = ""
    raw_key = parsed.named.get("configKey")
    if isinstance(raw_key, str):
        config_key = raw_key
    base_uri = ""
    raw_uri = parsed.named.get("baseUri")
    if isinstance(raw_uri, str):
        base_uri = resolve_placeholders(raw_uri, properties)
    if config_key:
        configured = (
            properties.get(f"quarkus.rest-client.{config_key}.url")
            or properties.get(f"{config_key}/mp-rest/url")
            or ""
        )
        if configured:
            return resolve_placeholders(configured, properties), True
    return base_uri, False


def _join_client_url(base: str, path: str) -> str:
    if not base:
        return path or "/"
    if not path or path == "/":
        return base
    if "://" in base:
        return base.rstrip("/") + "/" + path.lstrip("/")
    return join_http_paths(base, path)


def _looks_like_jaxrs(source: str) -> bool:
    return (
        "@Path" in source
        or "@RegisterRestClient" in source
        or "jakarta.ws.rs" in source
        or "javax.ws.rs" in source
        or "RestClientBuilder" in source
        or "ClientBuilder" in source
    )


def _looks_like_reactive_routes(source: str) -> bool:
    return "@Route" in source or "@RouteBase" in source or "io.quarkus.vertx.web" in source


def _nearest_method_path(
    source: str, method_start: int, method_paths: list[tuple[str, int]]
) -> str:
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
    stripped = re.sub(r"@\w+(?:\([^)]*\))?", "", between)
    return stripped.strip() == ""
