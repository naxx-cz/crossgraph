"""NestJS HTTP controllers, HttpService clients, and microservice patterns."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import add_kafka, add_nats, add_rabbit_queue
from crossgraph.extract.web.emit import emit_client, emit_endpoint
from crossgraph.extract.web.textutil import collect_string_constants, join_prefix, resolve_url_expr
from crossgraph.ids import file_id

CONTROLLER = re.compile(
    r"""@Controller\(\s*(?:[\"'`](?P<prefix>[^\"'`]*)[\"'`]|\{[^}]*path\s*:\s*[\"'`](?P<path>[^\"'`]*)[\"'`])?""",
)
MAPPING = re.compile(
    r"""@(?P<verb>Get|Post|Put|Patch|Delete|Head|Options|All)\(\s*(?:[\"'`](?P<path>[^\"'`]*)[\"'`])?\s*\)"""
)
HTTP_SERVICE = re.compile(
    r"""(?:this\.)?(?:httpService|http)\s*\.\s*(?:axiosRef\s*\.\s*)?(?P<verb>get|post|put|patch|delete|head|request)\s*(?:<[^>]*>)?\s*\(\s*(?P<arg>[^,)]+)""",
    re.IGNORECASE,
)
MESSAGE_PATTERN = re.compile(
    r"""@(?P<kind>MessagePattern|EventPattern)\(\s*[\"'`](?P<pattern>[^\"'`]+)[\"'`]"""
)
CLIENT_SEND = re.compile(
    r"""\.(?P<verb>send|emit)\s*\(\s*[\"'`](?P<pattern>[^\"'`]+)[\"'`]"""
)


def extract_nestjs(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    looks_nest = (
        "@nestjs/" in source
        or "@Controller" in source
        or "@MessagePattern" in source
        or "@EventPattern" in source
        or "HttpService" in source
        or "httpService" in source
    )
    if not looks_nest:
        return result
    controller = CONTROLLER.search(source)
    prefix = ""
    if controller:
        prefix = controller.group("prefix") or controller.group("path") or ""
    if controller or MAPPING.search(source):
        for match in MAPPING.finditer(source):
            verb = match.group("verb")
            method = "ANY" if verb == "All" else verb.upper()
            path = join_prefix(prefix, match.group("path") or "")
            emit_endpoint(result, ctx, method, path, match.start(), "nestjs")
    constants = collect_string_constants(ctx)
    if "HttpService" in source or "httpService" in source or "@nestjs/axios" in source:
        for match in HTTP_SERVICE.finditer(source):
            url = resolve_url_expr(match.group("arg"), constants)
            if not url:
                continue
            verb = match.group("verb").upper()
            method = "GET" if verb == "REQUEST" else verb
            emit_client(result, ctx, method, url, match.start(), "nestjs-http")
    _extract_microservice_patterns(ctx, result)
    return result


def _extract_microservice_patterns(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if "@MessagePattern" not in source and "@EventPattern" not in source and ".send(" not in source and ".emit(" not in source:
        return
    if "@nestjs/microservices" not in source and "@MessagePattern" not in source and "@EventPattern" not in source:
        return
    owner = file_id(ctx.repo, ctx.relative_path)
    transport = _transport(source)
    extra = {"framework": "nestjs-microservices", "transport": transport}
    for match in MESSAGE_PATTERN.finditer(source):
        _emit_pattern(result, owner, match.group("pattern"), "consume", match.start(), source, transport, extra)
    if "ClientProxy" in source or "@Inject(" in source or "this." in source:
        for match in CLIENT_SEND.finditer(source):
            window = source[max(0, match.start() - 80) : match.start()]
            if "client" not in window.lower() and "proxy" not in window.lower():
                continue
            _emit_pattern(result, owner, match.group("pattern"), "produce", match.start(), source, transport, extra)


def _transport(source: str) -> str:
    lowered = source.lower()
    if "transport.nats" in lowered or "nats" in lowered:
        return "nats"
    if "transport.rmq" in lowered or "rabbit" in lowered or "amqp" in lowered:
        return "rabbitmq"
    if "transport.redis" in lowered:
        return "redis"
    return "kafka"


def _emit_pattern(
    result: Extraction,
    owner: str,
    pattern: str,
    role: str,
    index: int,
    source: str,
    transport: str,
    extra: dict,
) -> None:
    line = source[:index].count("\n") + 1
    if transport == "nats":
        add_nats(result, owner, pattern, role, line, extra)
        return
    if transport == "rabbitmq":
        add_rabbit_queue(result, owner, pattern, role, line, extra)
        return
    add_kafka(result, owner, pattern, role, line, extra)
