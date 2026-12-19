"""Cross-language gRPC server and client extractors."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.jvm.annotations import iter_annotations
from crossgraph.extract.rpc.emit import (
    add_grpc_calls,
    add_grpc_implements,
    canonical_rpc_name,
    canonical_service_name,
)
from crossgraph.extract.rpc.textutil import line_of, matching_brace, strip_c_comments

GRPC_HINT = re.compile(
    r"grpc|Grpc|GRPC|ImplBase|Servicer|pb2_grpc|_grpc|GrpcMethod|GrpcClient|GrpcService",
)

JAVA_IMPL = re.compile(
    r"(?:extends|implements|:)\s+(?P<owner>[\w.]*?(?P<service>\w+)Grpc(?:Kt)?\.(?:\w+)(?:ImplBase|CoroutineImplBase))",
)
JAVA_GRPC_SERVICE = re.compile(r"@GrpcService\b")
JAVA_OVERRIDE_METHOD = re.compile(
    r"(?:@Override\s+)?(?:public|protected|private)?\s*(?:static\s+)?(?:suspend\s+)?"
    r"(?:[\w.<>,\[\]\s?]+)\s+(?P<name>\w+)\s*\(",
)
JAVA_OVERRIDE = re.compile(
    r"(?:@Override|override)\b[\s\S]{0,200}?(?:fun\s+)?(?P<name>\w+)\s*\(",
)
JAVA_STUB_TYPE = re.compile(
    r"(?P<service>\w+)Grpc(?:Kt)?\.(?:\w+)?(?:BlockingStub|FutureStub|CoroutineStub|Stub)\b",
)
JAVA_STUB_FACTORY = re.compile(
    r"(?P<service>\w+)Grpc(?:Kt)?\.(?:newBlockingStub|newFutureStub|newStub|newCoroutineStub)\s*\(",
)
JAVA_GRPC_CLIENT = re.compile(r"@GrpcClient\b")
JAVA_FIELD = re.compile(
    r"(?:private|protected|public)?\s*(?:final\s+)?(?P<type>[\w.]+)\s+(?P<name>\w+)\s*[;=]",
)
CALL = re.compile(r"(?P<recv>\w+)\s*\.\s*(?P<method>\w+)\s*\(")

GO_REGISTER = re.compile(r"Register(?P<service>\w+)Server\s*\(")
GO_METHOD = re.compile(r"func\s+\([^)]+\)\s+(?P<name>[A-Z]\w*)\s*\(")
GO_CLIENT = re.compile(r"New(?P<service>\w+)Client\s*\(")
GO_ASSIGN_CLIENT = re.compile(
    r"(?P<var>\w+)\s*:?=\s*(?:[\w.]+\.)?New(?P<service>\w+)Client\s*\(",
)

PY_SERVICER = re.compile(
    r"class\s+(?P<cls>\w+)\s*\([^)]*?(?P<service>\w+)Servicer[^)]*\)\s*:",
)
PY_ADD_SERVICER = re.compile(r"add_(?P<service>\w+)Servicer_to_server\s*\(")
PY_STUB = re.compile(r"(?P<service>\w+)Stub\s*\(")
PY_ASSIGN_STUB = re.compile(r"(?P<var>\w+)\s*=\s*(?:[\w.]+\.)?(?P<service>\w+)Stub\s*\(")
PY_METHOD = re.compile(r"^\s+def\s+(?P<name>\w+)\s*\(", re.MULTILINE)

JS_ADD_SERVICE = re.compile(
    r"addService\s*\(\s*(?:[\w.]+\.)?(?P<service>\w+)(?:Service)?\s*,\s*\{",
)
JS_CLIENT_NEW = re.compile(r"new\s+(?:[\w.]+\.)?(?P<service>\w+)Client\s*\(")
JS_ASSIGN_CLIENT = re.compile(
    r"(?:const|let|var)?\s*(?P<var>\w+)\s*=\s*new\s+(?:[\w.]+\.)?(?P<service>\w+)Client\s*\(",
)
NEST_GRPC_METHOD = re.compile(
    r"@Grpc(?:Stream)?Method\s*\(\s*[\"'](?P<service>[^\"']+)[\"']\s*,\s*[\"'](?P<method>[^\"']+)[\"']",
)
NEST_GRPC_CLIENT = re.compile(r"@Client\s*\(\s*\{[\s\S]{0,400}?Transport\.GRPC", re.MULTILINE)
NEST_GET_SERVICE = re.compile(
    r"getService\s*<[^>]*>\s*\(\s*[\"'](?P<service>[^\"']+)[\"']\s*\)"
    r"|getService\s*\(\s*[\"'](?P<service2>[^\"']+)[\"']\s*\)",
)
JS_OBJECT_METHOD = re.compile(r"(?P<name>[A-Za-z_]\w*)\s*(?::|,|})")

SKIP_METHODS = {
    "wait_for_ready",
    "with_call",
    "future",
    "then",
    "catch",
    "bind",
    "close",
    "cancel",
    "on",
    "once",
    "emit",
    "pipe",
    "toString",
    "equals",
    "hashCode",
    "getChannel",
    "getCallOptions",
    "withInterceptors",
    "withDeadline",
    "withDeadlineAfter",
    "build",
    "newBuilder",
}


def extract_grpc_code(ctx: FileContext) -> Extraction:
    result = Extraction()
    language = ctx.language
    if language not in {"java", "kotlin", "python", "go", "javascript", "typescript", "tsx"}:
        return result
    source = ctx.source
    if not GRPC_HINT.search(source) and "addService" not in source and "Stub(" not in source:
        return result
    cleaned = strip_c_comments(source) if language != "python" else source
    if language in {"java", "kotlin"}:
        _extract_java(ctx, cleaned, result)
    elif language == "go":
        _extract_go(ctx, cleaned, result)
    elif language == "python":
        _extract_python(ctx, source, result)
    else:
        _extract_js(ctx, cleaned, result)
    return result


def _extract_java(ctx: FileContext, source: str, result: Extraction) -> None:
    services: set[str] = set()
    if JAVA_GRPC_SERVICE.search(source) or JAVA_IMPL.search(source):
        for match in JAVA_IMPL.finditer(source):
            services.add(canonical_service_name(match.group("service")))
        if not services:
            class_match = re.search(r"\b(?:class|object)\s+(\w+)", source)
            if class_match:
                name = class_match.group(1)
                for suffix in ("Impl", "Service", "Grpc"):
                    if name.endswith(suffix) and len(name) > len(suffix):
                        name = name[: -len(suffix)]
                        break
                services.add(canonical_service_name(name) or name)
        methods = _java_rpc_methods(source)
        for service in services:
            for method, line in methods:
                add_grpc_implements(
                    result,
                    ctx,
                    service,
                    method,
                    line=line,
                    extra={"framework": "grpc-java", "language": ctx.language},
                )

    stub_vars: dict[str, str] = {}
    for match in JAVA_STUB_TYPE.finditer(source):
        service = canonical_service_name(match.group("service"))
        window = source[match.end() : match.end() + 80]
        field = re.search(r"\b(\w+)\s*[;=)]", window)
        if field:
            stub_vars[field.group(1)] = service
    for match in JAVA_STUB_FACTORY.finditer(source):
        service = canonical_service_name(match.group("service"))
        prefix = source[max(0, match.start() - 80) : match.start()]
        assigned = re.search(r"(\w+)\s*=\s*$", prefix.strip()) or re.search(
            r"(\w+)\s*=\s*[\w.]*$", prefix
        )
        if assigned:
            stub_vars[assigned.group(1)] = service
        _emit_nearby_calls(ctx, source, match.end(), service, result, "grpc-java")
    if JAVA_GRPC_CLIENT.search(source):
        annotations = iter_annotations(source)
        for name, _args, start in annotations:
            if name != "GrpcClient":
                continue
            window = source[start : start + 240]
            typed = JAVA_STUB_TYPE.search(window)
            field = JAVA_FIELD.search(window)
            if typed and field:
                stub_vars[field.group("name")] = canonical_service_name(typed.group("service"))
    _emit_var_calls(ctx, source, stub_vars, result, "grpc-java")


def _java_rpc_methods(source: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    seen: set[str] = set()
    for match in JAVA_OVERRIDE.finditer(source):
        name = match.group("name")
        if name in {"class", "if", "for", "while", "switch"} or name in seen:
            continue
        seen.add(name)
        found.append((canonical_rpc_name(name), line_of(source, match.start())))
    if found:
        return found
    for match in JAVA_OVERRIDE_METHOD.finditer(source):
        name = match.group("name")
        if name[0].islower() and name not in seen:
            seen.add(name)
            found.append((canonical_rpc_name(name), line_of(source, match.start())))
    return found


def _extract_go(ctx: FileContext, source: str, result: Extraction) -> None:
    services = [canonical_service_name(match.group("service")) for match in GO_REGISTER.finditer(source)]
    if services:
        methods = []
        for match in GO_METHOD.finditer(source):
            name = match.group("name")
            if name.startswith(("MustEmbed", "Register")):
                continue
            methods.append((name, line_of(source, match.start())))
        for service in services:
            for method, line in methods:
                add_grpc_implements(
                    result,
                    ctx,
                    service,
                    method,
                    line=line,
                    extra={"framework": "grpc-go", "language": "go"},
                )
    stub_vars: dict[str, str] = {}
    for match in GO_ASSIGN_CLIENT.finditer(source):
        stub_vars[match.group("var")] = canonical_service_name(match.group("service"))
    for match in GO_CLIENT.finditer(source):
        service = canonical_service_name(match.group("service"))
        _emit_nearby_calls(ctx, source, match.end(), service, result, "grpc-go")
    _emit_var_calls(ctx, source, stub_vars, result, "grpc-go")


def _extract_python(ctx: FileContext, source: str, result: Extraction) -> None:
    servicers = list(PY_SERVICER.finditer(source))
    added = [canonical_service_name(match.group("service")) for match in PY_ADD_SERVICER.finditer(source)]
    for match in servicers:
        service = canonical_service_name(match.group("service"))
        class_body = _python_class_body(source, match.end())
        for method_match in PY_METHOD.finditer(class_body):
            name = method_match.group("name")
            if name.startswith("_"):
                continue
            add_grpc_implements(
                result,
                ctx,
                service,
                name,
                line=line_of(source, match.end() + method_match.start()),
                extra={"framework": "grpc-python", "language": "python"},
            )
    if added and not servicers:
        for service in added:
            for method_match in PY_METHOD.finditer(source):
                name = method_match.group("name")
                if name.startswith("_"):
                    continue
                add_grpc_implements(
                    result,
                    ctx,
                    service,
                    name,
                    line=line_of(source, method_match.start()),
                    extra={"framework": "grpc-python", "language": "python"},
                )
    stub_vars: dict[str, str] = {}
    for match in PY_ASSIGN_STUB.finditer(source):
        stub_vars[match.group("var")] = canonical_service_name(match.group("service"))
    for match in PY_STUB.finditer(source):
        service = canonical_service_name(match.group("service"))
        _emit_nearby_calls(ctx, source, match.end(), service, result, "grpc-python")
    _emit_var_calls(ctx, source, stub_vars, result, "grpc-python")


def _extract_js(ctx: FileContext, source: str, result: Extraction) -> None:
    for match in JS_ADD_SERVICE.finditer(source):
        service = canonical_service_name(match.group("service"))
        open_index = source.find("{", match.end() - 1)
        close_index = matching_brace(source, open_index) if open_index != -1 else -1
        body = source[open_index + 1 : close_index] if close_index != -1 else ""
        for method_match in JS_OBJECT_METHOD.finditer(body):
            name = method_match.group("name")
            if name in {"function", "async"}:
                continue
            add_grpc_implements(
                result,
                ctx,
                service,
                name,
                line=line_of(source, open_index + method_match.start()),
                extra={"framework": "grpc-js", "language": ctx.language},
            )
    for match in NEST_GRPC_METHOD.finditer(source):
        add_grpc_implements(
            result,
            ctx,
            match.group("service"),
            match.group("method"),
            line=line_of(source, match.start()),
            extra={"framework": "nestjs-grpc", "language": ctx.language},
        )
    stub_vars: dict[str, str] = {}
    for match in JS_ASSIGN_CLIENT.finditer(source):
        stub_vars[match.group("var")] = canonical_service_name(match.group("service"))
    for match in JS_CLIENT_NEW.finditer(source):
        service = canonical_service_name(match.group("service"))
        _emit_nearby_calls(ctx, source, match.end(), service, result, "grpc-js")
    if NEST_GRPC_CLIENT.search(source) or "getService" in source:
        for match in NEST_GET_SERVICE.finditer(source):
            service = match.group("service") or match.group("service2")
            prefix = source[max(0, match.start() - 60) : match.start()]
            assigned = re.search(r"(\w+)\s*=\s*(?:this\.\w+\.)?$", prefix)
            if assigned:
                stub_vars[assigned.group(1)] = canonical_service_name(service)
            _emit_nearby_calls(ctx, source, match.end(), canonical_service_name(service), result, "nestjs-grpc")
    _emit_var_calls(ctx, source, stub_vars, result, "grpc-js")


def _python_class_body(source: str, start: int) -> str:
    lines = source[start:].splitlines(keepends=True)
    body: list[str] = []
    for index, line in enumerate(lines):
        if index == 0:
            body.append(line)
            continue
        if line.strip() and not line.startswith((" ", "\t")):
            break
        body.append(line)
    return "".join(body)


def _emit_var_calls(
    ctx: FileContext,
    source: str,
    stub_vars: dict[str, str],
    result: Extraction,
    framework: str,
) -> None:
    if not stub_vars:
        return
    for match in CALL.finditer(source):
        recv = match.group("recv")
        method = match.group("method")
        service = stub_vars.get(recv)
        if not service or method in SKIP_METHODS or method.startswith("new"):
            continue
        add_grpc_calls(
            result,
            ctx,
            service,
            method,
            line=line_of(source, match.start()),
            extra={"framework": framework, "language": ctx.language},
        )


def _emit_nearby_calls(
    ctx: FileContext,
    source: str,
    start: int,
    service: str,
    result: Extraction,
    framework: str,
) -> None:
    window = source[start : start + 400]
    for match in CALL.finditer(window):
        method = match.group("method")
        if method in SKIP_METHODS or (method[0].isupper() and method.endswith("Stub")):
            continue
        if method in {"newBlockingStub", "newFutureStub", "newStub"}:
            continue
        add_grpc_calls(
            result,
            ctx,
            service,
            method,
            line=line_of(source, start + match.start()),
            extra={"framework": framework, "language": ctx.language},
        )
