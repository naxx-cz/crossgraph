"""Protocol Buffers `.proto` parser for packages, messages, and gRPC services."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.rpc.emit import add_grpc_defines, add_grpc_method, add_grpc_service
from crossgraph.extract.rpc.textutil import iter_named_blocks, line_of, strip_c_comments

PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
SYNTAX = re.compile(r"""^\s*syntax\s*=\s*[\"'](proto[23])[\"']\s*;""", re.MULTILINE)
RPC = re.compile(
    r"rpc\s+(?P<name>\w+)\s*\(\s*(?P<req_stream>stream\s+)?(?P<request>[\w.]+)\s*\)"
    r"\s*returns\s*\(\s*(?P<resp_stream>stream\s+)?(?P<response>[\w.]+)\s*\)",
)


def extract_proto(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.path.suffix.lower() != ".proto":
        return result
    source = strip_c_comments(ctx.source)
    package_match = PACKAGE.search(source)
    package = package_match.group(1) if package_match else None
    syntax_match = SYNTAX.search(source)
    syntax = syntax_match.group(1) if syntax_match else "proto2"
    messages = [name for name, _body, _start, _body_start in iter_named_blocks(source, "message")]
    services = iter_named_blocks(source, "service")
    for service, body, start, body_start in services:
        add_grpc_service(
            result,
            service,
            package=package,
            extra={"syntax": syntax, "messages": messages, "proto": True},
        )
        add_grpc_defines(
            result,
            ctx,
            service,
            package=package,
            line=line_of(source, start),
            extra={"syntax": syntax, "messages": messages},
        )
        for rpc in RPC.finditer(body):
            method = rpc.group("name")
            extra = {
                "syntax": syntax,
                "request": rpc.group("request"),
                "response": rpc.group("response"),
                "client_streaming": bool(rpc.group("req_stream")),
                "server_streaming": bool(rpc.group("resp_stream")),
                "messages": messages,
            }
            add_grpc_method(result, service, method, package=package, extra=extra)
            add_grpc_defines(
                result,
                ctx,
                service,
                method,
                package=package,
                line=line_of(source, body_start + rpc.start()),
                extra=extra,
            )
    return result
