"""ASP.NET Core, HttpClient/Refit, EF Core, MassTransit, and Confluent.Kafka extractors."""

from __future__ import annotations

import re

from crossgraph.extract.backends.emit import (
    emit_client,
    emit_endpoint,
    emit_sql_snippets,
    emit_table,
    first_string_arg,
    join_prefix,
    line_of,
)
from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import add_kafka, add_rabbit_queue
from crossgraph.ids import file_id

CLASS_DECL = re.compile(
    r"""(?:public|internal|private|protected|sealed|abstract|partial|\s)*class\s+(?P<name>[A-Za-z_][\w]*)""",
)
ROUTE_ATTR = re.compile(r"""\[Route\(\s*[\"'](?P<path>[^\"']+)[\"']\s*\)\]""")
HTTP_ATTR = re.compile(
    r"""\[Http(?P<verb>Get|Post|Put|Patch|Delete|Head|Options)(?:\(\s*[\"'](?P<path>[^\"']+)[\"']\s*\))?\]"""
)
MAP_GROUP = re.compile(
    r"""(?:(?:var|[\w.]+)\s+)?(?P<name>[A-Za-z_][\w]*)\s*=\s*(?P<parent>[A-Za-z_][\w]*)\s*\.\s*MapGroup\(\s*[\"'](?P<prefix>[^\"']+)[\"']""",
)
MAP_VERB = re.compile(
    r"""(?P<obj>[A-Za-z_][\w]*)\s*\.\s*Map(?P<verb>Get|Post|Put|Patch|Delete|Methods)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
HTTP_CLIENT = re.compile(
    r"""\.\s*(?P<verb>GetAsync|PostAsync|PostAsJsonAsync|PutAsync|PutAsJsonAsync|PatchAsync|DeleteAsync|GetFromJsonAsync|GetStringAsync)\(\s*(?P<args>[^,)]+)""",
)
HTTP_REQUEST = re.compile(
    r"""new\s+HttpRequestMessage\s*\(\s*HttpMethod\.(?P<method>Get|Post|Put|Patch|Delete|Head|Options)\s*,\s*(?P<url>[^)]+)\)""",
)
SEND_ASYNC = re.compile(r"""\.\s*SendAsync\s*\(""")
REFIT_ATTR = re.compile(
    r"""\[(?P<verb>Get|Post|Put|Patch|Delete|Head)\(\s*[\"'](?P<path>[^\"']+)[\"']\s*\)\]"""
)
DBSET = re.compile(r"""DbSet\s*<\s*(?P<entity>[A-Za-z_][\w.]*)\s*>""")
TABLE_ATTR = re.compile(r"""\[Table\(\s*[\"'](?P<table>[^\"']+)[\"']\s*\)\]""")
TO_TABLE = re.compile(
    r"""Entity\s*<\s*(?P<entity>[A-Za-z_][\w.]*)\s*>\s*\(\s*\)\s*\.\s*ToTable\(\s*[\"'](?P<table>[^\"']+)[\"']"""
)
EF_SQL = re.compile(
    r"""\.\s*(?:FromSqlRaw|FromSqlInterpolated|ExecuteSqlRaw|ExecuteSqlRawAsync|ExecuteSqlInterpolated|ExecuteSqlInterpolatedAsync|SqlQueryRaw)\s*\(\s*(?P<sql>(?:\$@|@\$|@|\$)?(?:\"\"\"[\s\S]*?\"\"\"|\"(?:\\.|[^\"])*\"))""",
)
MASSTRANSIT_CONSUMER = re.compile(r"""IConsumer\s*<\s*(?P<msg>[A-Za-z_][\w.]*)\s*>""")
MASSTRANSIT_PUBLISH = re.compile(
    r"""\.\s*(?P<verb>Publish|Send)(?:Async)?\s*(?:<\s*(?P<msg>[A-Za-z_][\w.]*)\s*>)?\s*\("""
)
KAFKA_PRODUCE = re.compile(
    r"""\.\s*Produce(?:Async)?\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
KAFKA_SUBSCRIBE = re.compile(
    r"""\.\s*Subscribe\s*\(\s*(?:new\s*\[\s*\]\s*\{)?\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
KAFKA_SUBSCRIBE_LIST = re.compile(
    r"""\.\s*Subscribe\s*\(\s*(?:new\s*(?:List|IEnumerable)?\s*<\s*string\s*>\s*)?\{(?P<body>[^}]+)\}""",
)
ASPNET_HINT = re.compile(
    r"""\[ApiController\]|\[Http(?:Get|Post|Put|Patch|Delete)|Map(?:Get|Post|Put|Patch|Delete|Group)|Microsoft\.AspNetCore"""
)
HTTP_CLIENT_HINT = re.compile(r"""\b(?:HttpClient|HttpRequestMessage|GetAsync|PostAsJsonAsync|Refit)\b""")
EF_HINT = re.compile(r"""\b(?:DbContext|DbSet|EntityFrameworkCore|FromSqlRaw|ExecuteSqlRaw|ToTable)\b""")
MASSTRANSIT_HINT = re.compile(r"""\b(?:MassTransit|IConsumer|IPublishEndpoint|ISendEndpoint)\b""")
KAFKA_HINT = re.compile(r"""\b(?:Confluent\.Kafka|ProduceAsync|ConsumerBuilder|ProducerBuilder)\b""")
CONTROLLER_TOKEN = re.compile(r"\[controller\]", re.IGNORECASE)
ACTION_TOKEN = re.compile(r"\[action\]", re.IGNORECASE)


def extract_dotnet(ctx: FileContext) -> Extraction:
    result = Extraction()
    _extract_aspnet(ctx, result)
    _extract_http_clients(ctx, result)
    _extract_efcore(ctx, result)
    result.extend(_extract_ef_sql(ctx))
    _extract_masstransit(ctx, result)
    _extract_confluent_kafka(ctx, result)
    return result


def _extract_aspnet(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not ASPNET_HINT.search(source) and "[Route(" not in source:
        return
    classes = _class_spans(source)
    for start, end, name in classes:
        body = source[start:end]
        if "[ApiController]" not in body and "Controller" not in name and "[Http" not in body and "[Route(" not in body:
            continue
        prefix = _controller_prefix(body, name)
        for match in HTTP_ATTR.finditer(body):
            path = match.group("path") or ""
            full = _expand_route_tokens(join_prefix(prefix, path), name)
            emit_endpoint(result, ctx, match.group("verb"), full, start + match.start(), "aspnet")
    prefixes = _map_group_prefixes(source)
    for match in MAP_VERB.finditer(source):
        method = "ANY" if match.group("verb") == "Methods" else match.group("verb")
        prefix = prefixes.get(match.group("obj"), "")
        emit_endpoint(
            result,
            ctx,
            method,
            join_prefix(prefix, match.group("path")),
            match.start(),
            "aspnet-minimal",
        )


def _class_spans(source: str) -> list[tuple[int, int, str]]:
    matches = list(CLASS_DECL.finditer(source))
    spans: list[tuple[int, int, str]] = []
    for index, match in enumerate(matches):
        start = _attribute_block_start(source, match.start())
        next_start = (
            _attribute_block_start(source, matches[index + 1].start())
            if index + 1 < len(matches)
            else len(source)
        )
        spans.append((start, next_start, match.group("name")))
    if not spans:
        spans.append((0, len(source), ""))
    return spans


def _attribute_block_start(source: str, class_index: int) -> int:
    line_start = source.rfind("\n", 0, class_index) + 1
    cursor = line_start
    while cursor > 0:
        prev_end = cursor - 1
        prev_start = source.rfind("\n", 0, prev_end) + 1
        line = source[prev_start:prev_end].strip()
        if not line or line.startswith("[") or line.startswith("//"):
            cursor = prev_start
            continue
        break
    return cursor


def _controller_prefix(body: str, class_name: str) -> str:
    # Prefer a Route attribute that appears before the first Http* method attribute.
    http_at = HTTP_ATTR.search(body)
    search_region = body[: http_at.start()] if http_at else body
    route = None
    for match in ROUTE_ATTR.finditer(search_region):
        route = match
    if route is None:
        route = ROUTE_ATTR.search(body)
    prefix = route.group("path") if route else ""
    return _expand_route_tokens(prefix, class_name)


def _expand_route_tokens(path: str, class_name: str) -> str:
    controller = class_name[: -len("Controller")] if class_name.endswith("Controller") else class_name
    expanded = CONTROLLER_TOKEN.sub(controller, path or "")
    expanded = ACTION_TOKEN.sub("", expanded)
    return expanded


def _map_group_prefixes(source: str) -> dict[str, str]:
    prefixes: dict[str, str] = {}
    for match in MAP_GROUP.finditer(source):
        parent = prefixes.get(match.group("parent"), "")
        prefixes[match.group("name")] = join_prefix(parent, match.group("prefix"))
    return prefixes


def _extract_http_clients(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if HTTP_CLIENT_HINT.search(source) or "HttpClient" in source:
        for match in HTTP_CLIENT.finditer(source):
            url = first_string_arg(match.group("args")) or match.group("args").strip().strip("\"'")
            method = _http_client_method(match.group("verb"))
            emit_client(result, ctx, method, url, match.start(), "httpclient")
        for match in HTTP_REQUEST.finditer(source):
            url = first_string_arg(match.group("url")) or match.group("url").strip().strip("\"'")
            emit_client(result, ctx, match.group("method"), url, match.start(), "httpclient")
        if SEND_ASYNC.search(source):
            for match in HTTP_REQUEST.finditer(source):
                url = first_string_arg(match.group("url")) or match.group("url").strip().strip("\"'")
                emit_client(result, ctx, match.group("method"), url, match.start(), "httpclient")
    if ("Refit" in source or REFIT_ATTR.search(source)) and (
        "interface " in source or "[Get(" in source or "[Post(" in source
    ):
        for match in REFIT_ATTR.finditer(source):
            emit_client(result, ctx, match.group("verb"), match.group("path"), match.start(), "refit")


def _http_client_method(verb: str) -> str:
    mapping = {
        "GetAsync": "GET",
        "GetFromJsonAsync": "GET",
        "GetStringAsync": "GET",
        "PostAsync": "POST",
        "PostAsJsonAsync": "POST",
        "PutAsync": "PUT",
        "PutAsJsonAsync": "PUT",
        "PatchAsync": "PATCH",
        "DeleteAsync": "DELETE",
    }
    return mapping.get(verb, "GET")


def _extract_efcore(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    tables_by_entity: dict[str, tuple[str, int]] = {}
    for match in TABLE_ATTR.finditer(source):
        class_match = CLASS_DECL.search(source[match.end() : match.end() + 200])
        entity = class_match.group("name") if class_match else match.group("table")
        tables_by_entity[entity] = (match.group("table"), match.start())
        emit_table(result, ctx, match.group("table"), match.start(), "efcore")
    for match in TO_TABLE.finditer(source):
        entity = match.group("entity").split(".")[-1]
        tables_by_entity[entity] = (match.group("table"), match.start())
        emit_table(result, ctx, match.group("table"), match.start(), "efcore")
    if not EF_HINT.search(source) and "DbSet<" not in source:
        return
    for match in DBSET.finditer(source):
        entity = match.group("entity").split(".")[-1]
        table, index = tables_by_entity.get(entity, (entity, match.start()))
        emit_table(result, ctx, table, index, "efcore")


def _extract_ef_sql(ctx: FileContext) -> Extraction:
    source = ctx.source
    snippets: list[tuple[str, int]] = []
    for match in EF_SQL.finditer(source):
        sql = first_string_arg(match.group("sql")) or match.group("sql")
        snippets.append((sql, line_of(source, match.start())))
    return emit_sql_snippets(ctx, snippets)


def _extract_masstransit(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not MASSTRANSIT_HINT.search(source):
        return
    owner = file_id(ctx.repo, ctx.relative_path)
    for match in MASSTRANSIT_CONSUMER.finditer(source):
        message = match.group("msg").split(".")[-1]
        add_rabbit_queue(
            result,
            owner,
            message,
            "consume",
            line_of(source, match.start()),
            {"broker": "masstransit", "message": message},
        )
    for match in MASSTRANSIT_PUBLISH.finditer(source):
        message = (match.group("msg") or "").split(".")[-1]
        if not message:
            window = source[match.end() : match.end() + 80]
            generic = re.search(r"<\s*([A-Za-z_][\w.]*)\s*>", source[match.start() : match.end() + 40])
            typed = re.search(r"new\s+([A-Za-z_][\w.]*)", window)
            message = (generic.group(1) if generic else typed.group(1) if typed else "").split(".")[-1]
        if not message:
            continue
        add_rabbit_queue(
            result,
            owner,
            message,
            "produce",
            line_of(source, match.start()),
            {"broker": "masstransit", "message": message, "op": match.group("verb").lower()},
        )


def _extract_confluent_kafka(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not KAFKA_HINT.search(source) and "Subscribe(" not in source and "ProduceAsync(" not in source:
        return
    owner = file_id(ctx.repo, ctx.relative_path)
    extra = {"client": "confluent-kafka-dotnet"}
    for match in KAFKA_PRODUCE.finditer(source):
        add_kafka(result, owner, match.group("topic"), "produce", line_of(source, match.start()), extra)
    for match in KAFKA_SUBSCRIBE.finditer(source):
        add_kafka(result, owner, match.group("topic"), "consume", line_of(source, match.start()), extra)
    for match in KAFKA_SUBSCRIBE_LIST.finditer(source):
        line = line_of(source, match.start())
        for topic in re.findall(r"""[\"']([^\"']+)[\"']""", match.group("body")):
            add_kafka(result, owner, topic, "consume", line, extra)
