"""HTTP endpoint and client-call extraction across backend and frontend stacks."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.http_paths import join_http_paths, normalize_method, normalize_path
from crossgraph.ids import file_id, http_client_call_id, http_endpoint_id
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

SPRING_METHOD_MAP = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "PatchMapping": "PATCH",
    "DeleteMapping": "DELETE",
    "RequestMapping": "ANY",
}

CLASS_REQUEST_MAPPING = re.compile(
    r"@(?:RequestMapping)\s*\(\s*(?:(?:value|path)\s*=\s*)?[\"']([^\"']+)[\"']",
)
SPRING_MAPPING = re.compile(
    r"@(?P<ann>GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping|RequestMapping)"
    r"(?:\s*\(\s*(?P<args>[^)]*)\))?",
)
SPRING_PATH_ARG = re.compile(r"(?:(?:value|path)\s*=\s*)?[\"']([^\"']+)[\"']")
SPRING_METHOD_ARG = re.compile(r"method\s*=\s*(?:RequestMethod\.)?([A-Z]+)")
FEIGN_CLIENT = re.compile(r"@FeignClient\b")
REST_CALL = re.compile(
    r"""(?:restTemplate|webClient|RestTemplate|WebClient)\s*\.\s*(?P<verb>getForObject|getForEntity|postForObject|postForEntity|put|delete|exchange|get|post|method)\s*\(""",
    re.IGNORECASE,
)

PY_ROUTE = re.compile(
    r"""@(?:[\w.]+\.)?(?P<verb>get|post|put|patch|delete|route|api_route)\(\s*[\"'](?P<path>[^\"']+)[\"'](?P<rest>[^)]*)\)""",
    re.IGNORECASE,
)
PY_FLASK_METHODS = re.compile(r"""methods\s*=\s*\[([^\]]+)\]""")
PY_CLIENT = re.compile(
    r"""(?:requests|httpx|aiohttp)\s*\.\s*(?P<verb>get|post|put|patch|delete|request)\(\s*[fF]?[\"'](?P<url>[^\"']+)[\"']""",
)

NODE_ROUTE = re.compile(
    r"""(?:app|router|server)\s*\.\s*(?P<verb>get|post|put|patch|delete|all)\(\s*[\"'`](?P<path>[^\"'`]+)[\"'`]""",
    re.IGNORECASE,
)
NEST_CONTROLLER = re.compile(r"""@Controller\(\s*[\"'`](?P<prefix>[^\"'`]*)[\"'`]?\s*\)""")
NEST_MAPPING = re.compile(
    r"""@(?P<verb>Get|Post|Put|Patch|Delete)\(\s*(?:[\"'`](?P<path>[^\"'`]*)[\"'`])?\s*\)"""
)
JS_CLIENT = re.compile(
    r"""(?:(?P<axios>axios)\s*\.\s*(?P<verb>get|post|put|patch|delete|request)|(?P<fetch>fetch))\(\s*[\"'`](?P<url>[^\"'`]+)[\"'`]""",
    re.IGNORECASE,
)
JS_AXIOS_CONFIG = re.compile(
    r"""axios\(\s*\{(?P<body>[^}]+)\}""",
    re.DOTALL,
)
JS_AXIOS_URL = re.compile(r"""url\s*:\s*[\"'`](?P<url>[^\"'`]+)[\"'`]""")
JS_AXIOS_METHOD = re.compile(r"""method\s*:\s*[\"'`](?P<method>[^\"'`]+)[\"'`]""")

GO_HANDLE = re.compile(
    r"""(?:HandleFunc|Handle)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
GO_ROUTER = re.compile(
    r"""\.(?P<verb>GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete|Any)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
GO_CLIENT = re.compile(
    r"""(?:http\.(?P<verb>Get|Post|Head)|(?:client|httpClient)\.(?P<verb2>Get|Post|Do))\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)

CSHARP_HTTP = re.compile(
    r"""\[Http(?P<verb>Get|Post|Put|Patch|Delete)(?:\(\s*[\"'](?P<path>[^\"']+)[\"']\s*\))?\]"""
)
CSHARP_ROUTE = re.compile(r"""\[Route\(\s*[\"'](?P<path>[^\"']+)[\"']\s*\)\]""")

STRING_URL = re.compile(r"""[\"'`]((?:https?://)?/?[A-Za-z0-9_.:${}/{}?-]+)[\"'`]""")


def extract_http(ctx: FileContext) -> Extraction:
    result = Extraction()
    language = ctx.language or ""
    if language in {"java", "kotlin"}:
        _extract_spring(ctx, result)
    if language == "python":
        _extract_python(ctx, result)
    if language in {"javascript", "typescript", "tsx"}:
        _extract_node(ctx, result)
        _extract_js_clients(ctx, result)
    if language == "go":
        _extract_go(ctx, result)
    if language == "csharp":
        _extract_csharp(ctx, result)
    if language in {"java", "kotlin", "python", "go", "csharp"}:
        _extract_generic_clients(ctx, result)
    return result


def _add_endpoint(
    result: Extraction,
    ctx: FileContext,
    method: str,
    path: str,
    line: int,
    framework: str,
) -> Node:
    normalized = normalize_path(path)
    http_method = normalize_method(method) if method != "ANY" else "ANY"
    node = Node(
        id=http_endpoint_id(ctx.repo, http_method, normalized),
        kind=NodeKind.HTTP_ENDPOINT,
        name=f"{http_method} {normalized}",
        qualified_name=f"{ctx.repo}:{http_method} {normalized}",
        repo=ctx.repo,
        path=ctx.relative_path,
        language=ctx.language,
        start_line=line,
        extra={"method": http_method, "path": normalized, "raw_path": path, "framework": framework},
    )
    result.nodes.append(node)
    result.edges.append(
        Edge(src=file_id(ctx.repo, ctx.relative_path), dst=node.id, kind=EdgeKind.DEFINES)
    )
    return node


def _add_client_call(
    result: Extraction,
    ctx: FileContext,
    method: str,
    url: str,
    line: int,
    client: str,
) -> Node | None:
    if not _looks_like_http_target(url):
        return None
    normalized = normalize_path(url)
    http_method = normalize_method(method)
    node = Node(
        id=http_client_call_id(ctx.repo, ctx.relative_path, line, http_method, normalized),
        kind=NodeKind.HTTP_CLIENT_CALL,
        name=f"{http_method} {normalized}",
        qualified_name=f"{ctx.repo}:{ctx.relative_path}:{line}:{http_method} {normalized}",
        repo=ctx.repo,
        path=ctx.relative_path,
        language=ctx.language,
        start_line=line,
        extra={
            "method": http_method,
            "path": normalized,
            "raw_url": url,
            "client": client,
        },
    )
    result.nodes.append(node)
    result.edges.append(
        Edge(src=file_id(ctx.repo, ctx.relative_path), dst=node.id, kind=EdgeKind.CONTAINS)
    )
    return node


def _looks_like_http_target(url: str) -> bool:
    value = url.strip()
    if not value or value in {".", "/"}:
        return False
    if value.startswith(("http://", "https://", "/")):
        return True
    return "/" in value and " " not in value


def _line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def _extract_spring(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    class_prefix = ""
    class_match = CLASS_REQUEST_MAPPING.search(source)
    if class_match:
        class_prefix = class_match.group(1)
    is_controller = "@RestController" in source or "@Controller" in source
    is_feign = bool(FEIGN_CLIENT.search(source))
    for match in SPRING_MAPPING.finditer(source):
        annotation = match.group("ann")
        args = match.group("args") or ""
        path_match = SPRING_PATH_ARG.search(args)
        path = path_match.group(1) if path_match else ""
        method = SPRING_METHOD_MAP[annotation]
        method_match = SPRING_METHOD_ARG.search(args)
        if method_match:
            method = method_match.group(1)
        full_path = join_http_paths(class_prefix, path)
        line = _line_of(source, match.start())
        if is_feign:
            _add_client_call(result, ctx, method if method != "ANY" else "GET", full_path, line, "feign")
        elif is_controller:
            _add_endpoint(result, ctx, method, full_path, line, "spring")
    for match in REST_CALL.finditer(source):
        window = source[match.end() : match.end() + 240]
        url_match = STRING_URL.search(window)
        if not url_match:
            continue
        verb = match.group("verb").lower()
        method = {
            "getforobject": "GET",
            "getforentity": "GET",
            "get": "GET",
            "postforobject": "POST",
            "postforentity": "POST",
            "post": "POST",
            "put": "PUT",
            "delete": "DELETE",
        }.get(verb, "GET")
        _add_client_call(
            result,
            ctx,
            method,
            url_match.group(1),
            _line_of(source, match.start()),
            "spring-http",
        )


def _extract_python(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in PY_ROUTE.finditer(source):
        verb = match.group("verb").lower()
        path = match.group("path")
        rest = match.group("rest") or ""
        line = _line_of(source, match.start())
        if verb in {"route", "api_route"}:
            methods_match = PY_FLASK_METHODS.search(rest)
            methods = ["GET"]
            if methods_match:
                methods = re.findall(r"[A-Za-z]+", methods_match.group(1))
            for method in methods:
                _add_endpoint(result, ctx, method, path, line, "flask")
        else:
            framework = "fastapi" if "fastapi" in source.lower() or "APIRouter" in source else "python"
            _add_endpoint(result, ctx, verb, path, line, framework)
    for match in PY_CLIENT.finditer(source):
        verb = match.group("verb").upper()
        method = "GET" if verb == "REQUEST" else verb
        _add_client_call(
            result,
            ctx,
            method,
            match.group("url"),
            _line_of(source, match.start()),
            "python-http",
        )


def _extract_node(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in NODE_ROUTE.finditer(source):
        _add_endpoint(
            result,
            ctx,
            match.group("verb"),
            match.group("path"),
            _line_of(source, match.start()),
            "express",
        )
    controller = NEST_CONTROLLER.search(source)
    prefix = controller.group("prefix") if controller else ""
    if controller or "@Get(" in source or "@Post(" in source:
        for match in NEST_MAPPING.finditer(source):
            path = match.group("path") or ""
            _add_endpoint(
                result,
                ctx,
                match.group("verb"),
                join_http_paths(prefix, path),
                _line_of(source, match.start()),
                "nestjs",
            )


def _extract_js_clients(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in JS_CLIENT.finditer(source):
        if match.group("fetch"):
            method = "GET"
            client = "fetch"
        else:
            method = (match.group("verb") or "GET").upper()
            client = "axios"
        _add_client_call(
            result,
            ctx,
            method,
            match.group("url"),
            _line_of(source, match.start()),
            client,
        )
    for match in JS_AXIOS_CONFIG.finditer(source):
        body = match.group("body")
        url_match = JS_AXIOS_URL.search(body)
        if not url_match:
            continue
        method_match = JS_AXIOS_METHOD.search(body)
        method = method_match.group("method") if method_match else "GET"
        _add_client_call(
            result,
            ctx,
            method,
            url_match.group("url"),
            _line_of(source, match.start()),
            "axios",
        )


def _extract_go(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in GO_HANDLE.finditer(source):
        _add_endpoint(
            result,
            ctx,
            "ANY",
            match.group("path"),
            _line_of(source, match.start()),
            "net/http",
        )
    framework = "gin" if "gin-gonic" in source or "gin." in source else "echo" if "labstack/echo" in source else "go"
    for match in GO_ROUTER.finditer(source):
        _add_endpoint(
            result,
            ctx,
            match.group("verb"),
            match.group("path"),
            _line_of(source, match.start()),
            framework,
        )
    for match in GO_CLIENT.finditer(source):
        verb = match.group("verb") or match.group("verb2") or "GET"
        method = "GET" if verb == "Do" else verb.upper()
        _add_client_call(
            result,
            ctx,
            method,
            match.group("url"),
            _line_of(source, match.start()),
            "go-http",
        )


def _extract_csharp(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    route = CSHARP_ROUTE.search(source)
    prefix = route.group("path") if route else ""
    for match in CSHARP_HTTP.finditer(source):
        path = match.group("path") or ""
        _add_endpoint(
            result,
            ctx,
            match.group("verb"),
            join_http_paths(prefix, path),
            _line_of(source, match.start()),
            "aspnet",
        )


def _extract_generic_clients(ctx: FileContext, result: Extraction) -> None:
    # Already handled by language-specific client regexes; kept as an extension hook.
    return
