"""Frontend and TS/JS HTTP client extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.web.emit import emit_client
from crossgraph.extract.web.textutil import collect_string_constants, join_prefix, resolve_url_expr
from crossgraph.http_paths import extract_path

HTTP_VERBS = "get|post|put|patch|delete|head|options"
AXIOS_CREATE = re.compile(
    r"""(?:export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_][\w]*)\s*=\s*axios\.create\(\s*\{(?P<body>[\s\S]*?)\}\s*\)"""
)
BASE_URL = re.compile(
    r"""baseURL\s*:\s*(?:[\"'`](?P<lit>[^\"'`]+)[\"'`]|(?P<ident>[A-Za-z_][\w.]*))"""
)
AXIOS_CALL = re.compile(
    rf"""(?P<obj>axios|[A-Za-z_][\w]*)\s*\.\s*(?P<verb>{HTTP_VERBS}|request)\s*(?:<[^;()]*>)?\s*\(\s*(?P<arg>(?:[\"'`][^\"'`]*[\"'`])|(?:[A-Za-z_][\w.]*))""",
    re.IGNORECASE,
)
AXIOS_CONFIG = re.compile(r"""(?:axios|[A-Za-z_][\w]*)\s*\(\s*\{(?P<body>[^}]+)\}""", re.DOTALL)
CONFIG_URL = re.compile(
    r"""url\s*:\s*(?:[\"'`](?P<lit>[^\"'`]+)[\"'`]|(?P<ident>[A-Za-z_][\w.]*))"""
)
CONFIG_METHOD = re.compile(r"""method\s*:\s*[\"'`](?P<method>[^\"'`]+)[\"'`]""", re.IGNORECASE)
ANGULAR_CALL = re.compile(
    rf"""(?:this\.)?(?:http|httpClient)\s*\.\s*(?P<verb>{HTTP_VERBS})\s*(?:<[^;()]*>)?\s*\(\s*(?P<arg>(?:[\"'`][^\"'`]*[\"'`])|(?:[A-Za-z_][\w.]*))""",
    re.IGNORECASE,
)
FETCH_CALL = re.compile(
    rf"""\b(?P<fn>fetch|ofetch|\$fetch|ky)\s*(?:\.\s*(?P<verb>{HTTP_VERBS}))?\s*\(\s*(?P<arg>(?:[\"'`][^\"'`]*[\"'`])|(?:[A-Za-z_][\w.]*))(?P<rest>\s*,\s*\{{[\s\S]*?\}})?""",
    re.IGNORECASE,
)
SWR_CALL = re.compile(
    r"""\buseSWR(?:Immutable|Infinite|Mutation)?\s*(?:<[^;()]*>)?\s*\(\s*(?P<arg>(?:[\"'`][^\"'`]*[\"'`])|(?:[A-Za-z_][\w.]*))"""
)
SKIP_AXIOS_OBJECTS = {
    "router",
    "app",
    "server",
    "fastify",
    "params",
    "query",
    "headers",
    "map",
    "cache",
    "localStorage",
    "sessionStorage",
    "document",
    "window",
}


def extract_web_clients(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    constants = collect_string_constants(ctx)
    axios_prefixes = _axios_prefixes(source, constants)
    _extract_axios(ctx, result, constants, axios_prefixes)
    _extract_angular(ctx, result, constants)
    _extract_fetch_family(ctx, result, constants)
    _extract_swr(ctx, result, constants)
    return result


def _axios_prefixes(source: str, constants: dict[str, str]) -> dict[str, str]:
    prefixes: dict[str, str] = {"axios": ""}
    for match in AXIOS_CREATE.finditer(source):
        body = match.group("body")
        base_match = BASE_URL.search(body)
        prefix = ""
        if base_match:
            if base_match.group("lit"):
                prefix = base_match.group("lit")
            elif base_match.group("ident"):
                prefix = constants.get(base_match.group("ident").split(".")[-1], "")
        prefixes[match.group("name")] = prefix
    return prefixes


def _extract_axios(
    ctx: FileContext,
    result: Extraction,
    constants: dict[str, str],
    prefixes: dict[str, str],
) -> None:
    source = ctx.source
    known = set(prefixes)
    if "axios" not in source and known == {"axios"}:
        return
    for match in AXIOS_CALL.finditer(source):
        obj = match.group("obj")
        if obj in SKIP_AXIOS_OBJECTS:
            continue
        if obj not in known and obj not in {"axios", "api", "client", "http", "httpClient", "instance"}:
            continue
        if obj != "axios" and obj not in known and "axios" not in source:
            continue
        url = resolve_url_expr(match.group("arg"), constants)
        if not url:
            continue
        prefix = prefixes.get(obj, "")
        verb = match.group("verb").upper()
        method = "GET" if verb == "REQUEST" else verb
        emit_client(result, ctx, method, _apply_prefix(prefix, url), match.start(), "axios")
    for match in AXIOS_CONFIG.finditer(source):
        body = match.group("body")
        url_match = CONFIG_URL.search(body)
        if not url_match:
            continue
        raw = url_match.group("lit") or constants.get((url_match.group("ident") or "").split(".")[-1], "")
        if not raw:
            continue
        method_match = CONFIG_METHOD.search(body)
        method = method_match.group("method") if method_match else "GET"
        emit_client(result, ctx, method, raw, match.start(), "axios")


def _extract_angular(ctx: FileContext, result: Extraction, constants: dict[str, str]) -> None:
    source = ctx.source
    if "HttpClient" not in source and "@angular/" not in source:
        return
    for match in ANGULAR_CALL.finditer(source):
        url = resolve_url_expr(match.group("arg"), constants)
        if not url:
            continue
        emit_client(result, ctx, match.group("verb"), url, match.start(), "angular-http")


def _extract_fetch_family(ctx: FileContext, result: Extraction, constants: dict[str, str]) -> None:
    source = ctx.source
    for match in FETCH_CALL.finditer(source):
        url = resolve_url_expr(match.group("arg"), constants)
        if not url:
            continue
        fn = match.group("fn")
        verb = match.group("verb")
        rest = match.group("rest") or ""
        if verb:
            method = verb.upper()
        else:
            method_match = CONFIG_METHOD.search(rest)
            method = method_match.group("method") if method_match else "GET"
        client = {
            "fetch": "fetch",
            "ofetch": "ofetch",
            "$fetch": "$fetch",
            "ky": "ky",
        }.get(fn, fn)
        emit_client(result, ctx, method, url, match.start(), client)


def _extract_swr(ctx: FileContext, result: Extraction, constants: dict[str, str]) -> None:
    source = ctx.source
    if "useSWR" not in source:
        return
    for match in SWR_CALL.finditer(source):
        url = resolve_url_expr(match.group("arg"), constants)
        if not url:
            continue
        emit_client(result, ctx, "GET", url, match.start(), "swr")


def _apply_prefix(prefix: str, url: str) -> str:
    if not prefix:
        return url
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("/") and extract_path(prefix) != "/" and url.startswith(extract_path(prefix)):
        return url
    return join_prefix(prefix, url)
