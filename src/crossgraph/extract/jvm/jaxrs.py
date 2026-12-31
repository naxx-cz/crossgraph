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
from crossgraph.extract.jvm.webxml import load_webxml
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
    r"""(?:RestClientBuilder|ClientBuilder)[\s\S]{0,240}?(?:baseUri|uri|target)\s*\(\s*(?:URI\.create\s*\(\s*)?[\"'](?P<url>[^\"']+)[\"']""",
)
CLIENT_TARGET = re.compile(
    r"""\.target\s*\(\s*(?:URI\.create\s*\(\s*)?[\"'](?P<url>[^\"']+)[\"']\s*\)?"""
)
CLIENT_PATH = re.compile(r"""\.path\s*\(\s*(?:[\"'](?P<path>[^\"']+)[\"']|(?P<var>[^)]+))\)""")
CLIENT_VERB = re.compile(
    r"""\.(?:request\s*\([^)]*\)\s*\.)?(?P<verb>get|post|put|delete|head|options|method)\s*\("""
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
PACKAGE_NAME = re.compile(r"""^\s*package\s+([\w.]+)\s*;""", re.MULTILINE)
TYPE_NAME = re.compile(r"""\b(?:class|interface|record)\s+([A-Za-z_][\w]*)""")
LOCATOR_METHOD = re.compile(
    r"""@Path\s*\(\s*[\"'](?P<path>[^\"']+)[\"']\s*\)\s+"""
    r"""(?:public|protected|private|static|\s)+(?P<ret>[A-Za-z_][\w.]*)\s+(?P<name>[A-Za-z_][\w]*)\s*\("""
)
HTTP_VERB_NEAR = re.compile(r"""@(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b""")
TYPE_DECL = re.compile(r"""\b(?:class|interface|record)\s+[A-Za-z_][\w]*""")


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
    class_decl = TYPE_DECL.search(source)
    class_start = class_decl.start() if class_decl else 0
    method_paths = [
        (args, start)
        for name, args, start in iter_annotations(source)
        if name == "Path" and start > class_start
    ]
    operations: list[tuple[str, str, int]] = []
    for name, _args, start in iter_annotations(source):
        method = JAXRS_METHODS.get(name)
        if method is None:
            continue
        operations.append((method, _nearest_method_path(source, start, method_paths), start))
    return operations


def jaxrs_class_path(source: str) -> str:
    class_decl = TYPE_DECL.search(source)
    class_start = class_decl.start() if class_decl else len(source)
    for name, args, start in iter_annotations(source):
        if name == "Path" and start < class_start:
            return annotation_path(args)
    return ""


def quarkus_http_prefix(repo_root: Path, properties: dict[str, str]) -> str:
    parts = [
        properties.get("quarkus.http.root-path", ""),
        properties.get("quarkus.rest.path", "") or properties.get("quarkus.resteasy.path", ""),
        load_application_path(repo_root) or load_webxml(repo_root).jaxrs_prefix,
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


@lru_cache(maxsize=32)
def load_resource_sources(repo_root: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if not repo_root.exists():
        return mapping
    for path in repo_root.rglob("*"):
        if path.suffix.lower() not in {".java", ".kt"} or not path.is_file():
            continue
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = TYPE_NAME.search(source)
        if match:
            mapping[match.group(1)] = source
    return mapping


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
    if not is_client:
        _extract_subresource_locators(ctx, result, properties, class_path, prefix, framework)
    _extract_jaxrs_clients(ctx, result, properties)


def _extract_subresource_locators(
    ctx: FileContext,
    result: Extraction,
    properties: dict[str, str],
    class_path: str,
    prefix: str,
    framework: str,
) -> None:
    source = ctx.source
    resources = load_resource_sources(ctx.repo_root)
    for match in LOCATOR_METHOD.finditer(source):
        prefix_src = source[: match.start()]
        cut = max(prefix_src.rfind("}"), prefix_src.rfind(";"), prefix_src.rfind("{"))
        if HTTP_VERB_NEAR.search(prefix_src[cut + 1 :]):
            continue
        return_type = match.group("ret").split(".")[-1]
        if return_type in {"void", "String", "Response"} or return_type not in resources:
            continue
        locator_path = resolve_placeholders(match.group("path"), properties)
        child_source = resources[return_type]
        child_class_path = resolve_placeholders(jaxrs_class_path(child_source), properties)
        base = join_http_paths(class_path, locator_path)
        if child_class_path:
            base = join_http_paths(base, child_class_path)
        if prefix:
            base = join_http_paths(prefix, base)
        line = line_of(source, match.start())
        child_ops = jaxrs_operations(child_source)
        if not child_ops:
            add_endpoint(result, ctx, "ANY", base, line, framework)
            continue
        for method, method_path, _start in child_ops:
            full_path = join_http_paths(base, resolve_placeholders(method_path, properties))
            add_endpoint(result, ctx, method, full_path, line, framework)


def _extract_jaxrs_clients(
    ctx: FileContext, result: Extraction, properties: dict[str, str]
) -> None:
    source = ctx.source
    seen: set[tuple[str, str, int]] = set()
    for match in CLIENT_TARGET.finditer(source):
        window = source[match.start() : match.start() + 500]
        url = resolve_placeholders(match.group("url"), properties)
        for path_match in CLIENT_PATH.finditer(window):
            if path_match.start() > _statement_end(window):
                break
            segment = path_match.group("path")
            url = _join_client_url(url, segment if segment is not None else "{}")
        verb_match = CLIENT_VERB.search(window)
        method = "GET"
        if verb_match:
            verb = verb_match.group("verb")
            method = "GET" if verb == "method" else verb.upper()
        line = line_of(source, match.start())
        key = (method, url, line)
        if key in seen:
            continue
        seen.add(key)
        add_client_call(result, ctx, method, url, line, "jaxrs-client")
    for match in CLIENT_BUILDER.finditer(source):
        url = resolve_placeholders(match.group("url"), properties)
        line = line_of(source, match.start())
        if any(item[1] == url or item[1].startswith(url) for item in seen):
            continue
        add_client_call(result, ctx, "GET", url, line, "jaxrs-client")


def _statement_end(window: str) -> int:
    semi = window.find(";")
    return semi if semi >= 0 else len(window)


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
    type_match = TYPE_NAME.search(source)
    simple = type_match.group(1) if type_match else ""
    package_match = PACKAGE_NAME.search(source)
    fqcn = f"{package_match.group(1)}.{simple}" if package_match and simple else simple
    keys = [
        f"quarkus.rest-client.{config_key}.url" if config_key else "",
        f"{config_key}/mp-rest/url" if config_key else "",
        f"{fqcn}/mp-rest/url" if fqcn else "",
        f"{simple}/mp-rest/url" if simple else "",
    ]
    for key in keys:
        if key and properties.get(key):
            return resolve_placeholders(properties[key], properties), True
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
