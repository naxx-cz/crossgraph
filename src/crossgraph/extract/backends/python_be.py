"""Python backend extractors for FastAPI, Flask, Django, HTTP clients, Celery, and ORMs."""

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
from crossgraph.extract.messaging.emit import add_rabbit_queue
from crossgraph.ids import file_id

HTTP_VERBS = ("get", "post", "put", "patch", "delete", "head", "options")
PY_ASSIGN_ROUTER = re.compile(
    r"""(?P<name>[A-Za-z_][\w]*)\s*=\s*(?:fastapi\.)?APIRouter\s*\((?P<args>[^)]*)\)""",
)
PY_ASSIGN_BLUEPRINT = re.compile(
    r"""(?P<name>[A-Za-z_][\w]*)\s*=\s*(?:flask\.)?Blueprint\s*\((?P<args>[^)]*)\)""",
)
PY_INCLUDE_ROUTER = re.compile(
    r"""(?:[\w.]+\.)?include_router\(\s*(?P<router>[A-Za-z_][\w.]*)\s*(?P<rest>[^)]*)\)""",
)
PY_REGISTER_BLUEPRINT = re.compile(
    r"""(?:[\w.]+\.)?register_blueprint\(\s*(?P<bp>[A-Za-z_][\w.]*)\s*(?P<rest>[^)]*)\)""",
)
PY_PREFIX_KW = re.compile(r"""(?:prefix|url_prefix)\s*=\s*[\"'](?P<prefix>[^\"']+)[\"']""")
PY_ROUTE = re.compile(
    r"""@(?P<obj>[A-Za-z_][\w.]*)\.(?P<verb>get|post|put|patch|delete|head|options|route|api_route)\(\s*(?P<args>.*?)\)""",
    re.IGNORECASE | re.DOTALL,
)
PY_FLASK_METHODS = re.compile(r"""methods\s*=\s*\[(?P<methods>[^\]]+)\]""")
DJANGO_PATH = re.compile(
    r"""(?:path|re_path)\(\s*(?:r|R)?[\"'](?P<path>[^\"']+)[\"']\s*,\s*(?P<view>[A-Za-z_][\w.]*)""",
)
DRF_REGISTER = re.compile(
    r"""(?:[\w.]+\.)?register\(\s*(?:r|R)?[\"'](?P<prefix>[^\"']+)[\"']\s*,\s*(?P<viewset>[A-Za-z_][\w.]*)""",
)
API_VIEW = re.compile(
    r"""@api_view\(\s*\[(?P<methods>[^\]]+)\]\s*\)\s*(?:@[^\n]+\s*)*def\s+(?P<name>[A-Za-z_][\w]*)""",
    re.DOTALL,
)
DJANGO_MODEL = re.compile(
    r"""class\s+(?P<name>[A-Za-z_][\w]*)\s*\(\s*(?:models\.)?Model\s*\)\s*:""",
)
DJANGO_DB_TABLE = re.compile(r"""db_table\s*=\s*[\"'](?P<table>[^\"']+)[\"']""")
PY_TABLENAME = re.compile(r"""__tablename__\s*=\s*[\"'](?P<table>[^\"']+)[\"']""")
SQLALCHEMY_EXECUTE = re.compile(
    r"""(?:session|db|conn|connection|engine|Session)\s*\.\s*(?:execute|executemany|scalar|scalars)\(\s*(?:text\s*\(\s*)?(?P<sql>(?:f|F|r|R)?[\"'].*?[\"'])""",
    re.DOTALL,
)
TEXT_SQL = re.compile(
    r"""\btext\(\s*(?P<sql>(?:f|F|r|R)?(?:\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''|\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'))""",
)
PY_CLIENT_MOD = re.compile(
    r"""(?:requests|httpx|aiohttp)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options|request)\(\s*(?P<args>.*?)\)""",
    re.IGNORECASE | re.DOTALL,
)
PY_CLIENT_INST = re.compile(
    r"""(?P<obj>client|session|http|http_client|async_client|api)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options|request)\(\s*(?P<args>.*?)\)""",
    re.IGNORECASE | re.DOTALL,
)
PY_REQUEST_METHOD = re.compile(r"""(?:method\s*=\s*)?[\"'](?P<method>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)[\"']""")
CELERY_TASK = re.compile(
    r"""@(?:[\w.]+\.)?(?:task|shared_task)(?:\((?P<args>[^)]*)\))?\s*(?:@[^\n]+\s*)*def\s+(?P<name>[A-Za-z_][\w]*)""",
    re.DOTALL,
)
CELERY_NAME = re.compile(r"""(?:name\s*=\s*)?[\"'](?P<name>[^\"']+)[\"']""")
CELERY_DELAY = re.compile(
    r"""(?P<task>[A-Za-z_][\w.]*)\s*\.\s*(?:delay|apply_async)\s*\(""",
)
CELERY_SEND = re.compile(
    r"""(?:[\w.]+\.)?send_task\(\s*[\"'](?P<name>[^\"']+)[\"']""",
)
CLIENT_HINT = re.compile(r"\b(?:requests|httpx|aiohttp|AsyncClient|ClientSession)\b")
DJANGO_HINT = re.compile(r"\b(?:django|urlpatterns|api_view|rest_framework|models\.Model)\b")
FASTAPI_HINT = re.compile(r"\b(?:fastapi|FastAPI|APIRouter|starlette)\b")
FLASK_HINT = re.compile(r"\b(?:flask|Flask|Blueprint)\b")
CELERY_HINT = re.compile(r"\b(?:celery|shared_task|Celery)\b")


def extract_python_backend(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    prefixes = _python_prefixes(source)
    _extract_python_routes(ctx, result, prefixes)
    _extract_django(ctx, result)
    _extract_python_clients(ctx, result)
    _extract_celery(ctx, result)
    _extract_python_orm(ctx, result)
    result.extend(_extract_python_sql(ctx))
    return result


def _python_prefixes(source: str) -> dict[str, str]:
    prefixes: dict[str, str] = {}
    for match in PY_ASSIGN_ROUTER.finditer(source):
        prefixes[match.group("name")] = _kw_prefix(match.group("args"))
    for match in PY_ASSIGN_BLUEPRINT.finditer(source):
        prefixes[match.group("name")] = _kw_prefix(match.group("args"))
    for match in PY_INCLUDE_ROUTER.finditer(source):
        name = match.group("router").split(".")[-1]
        extra = _kw_prefix(match.group("rest"))
        prefixes[name] = join_prefix(extra, prefixes.get(name, ""))
    for match in PY_REGISTER_BLUEPRINT.finditer(source):
        name = match.group("bp").split(".")[-1]
        extra = _kw_prefix(match.group("rest"))
        prefixes[name] = join_prefix(extra, prefixes.get(name, ""))
    return prefixes


def _kw_prefix(args: str) -> str:
    match = PY_PREFIX_KW.search(args or "")
    return match.group("prefix") if match else ""


def _extract_python_routes(ctx: FileContext, result: Extraction, prefixes: dict[str, str]) -> None:
    source = ctx.source
    framework = _python_framework(source)
    for match in PY_ROUTE.finditer(source):
        obj = match.group("obj").split(".")[-1]
        verb = match.group("verb").lower()
        args = match.group("args") or ""
        path = first_string_arg(args)
        if not path:
            continue
        prefix = prefixes.get(obj, "")
        full_path = join_prefix(prefix, path)
        if verb in {"route", "api_route"}:
            methods_match = PY_FLASK_METHODS.search(args)
            methods = ["GET"]
            if methods_match:
                methods = re.findall(r"[A-Za-z]+", methods_match.group("methods"))
            for method in methods:
                emit_endpoint(result, ctx, method, full_path, match.start(), framework)
        else:
            emit_endpoint(result, ctx, verb, full_path, match.start(), framework)


def _python_framework(source: str) -> str:
    if FASTAPI_HINT.search(source):
        return "fastapi"
    if FLASK_HINT.search(source):
        return "flask"
    if DJANGO_HINT.search(source):
        return "django"
    return "python"


def _extract_django(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if (
        not DJANGO_HINT.search(source)
        and "urlpatterns" not in source
        and "api_view" not in source
        and "router.register" not in source
        and "re_path(" not in source
        and "path(" not in source
    ):
        return
    view_methods = _api_view_methods(source)
    view_paths: dict[str, list[str]] = {}
    for match in DJANGO_PATH.finditer(source):
        raw = match.group("path")
        path = _django_route_path(raw, is_regex="re_path(" in source[max(0, match.start() - 8) : match.start() + 8])
        view = match.group("view").split(".")[-1]
        view_paths.setdefault(view, []).append(path)
        methods = view_methods.get(view) or ["ANY"]
        for method in methods:
            emit_endpoint(result, ctx, method, path, match.start(), "django")
    for match in DRF_REGISTER.finditer(source):
        prefix = _django_route_path(match.group("prefix"), is_regex=False)
        collection = join_prefix("/", prefix)
        detail = join_prefix(collection, "{}")
        for method in ("GET", "POST"):
            emit_endpoint(result, ctx, method, collection, match.start(), "drf")
        for method in ("GET", "PUT", "PATCH", "DELETE"):
            emit_endpoint(result, ctx, method, detail, match.start(), "drf")
    for match in API_VIEW.finditer(source):
        name = match.group("name")
        methods = re.findall(r"[A-Za-z]+", match.group("methods"))
        paths = view_paths.get(name) or [f"/{name}"]
        for path in paths:
            for method in methods:
                emit_endpoint(result, ctx, method, path, match.start(), "drf")


def _api_view_methods(source: str) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for match in API_VIEW.finditer(source):
        mapping[match.group("name")] = re.findall(r"[A-Za-z]+", match.group("methods"))
    return mapping


def _django_route_path(raw: str, *, is_regex: bool) -> str:
    value = raw.strip()
    if is_regex or value.startswith("^") or "(?P<" in value:
        if value.startswith("^"):
            value = value[1:]
        if value.endswith("$"):
            value = value[:-1]
        value = re.sub(r"\(\?P<[^>]+>[^)]+\)", "{}", value)
        value = re.sub(r"\([^)]+\)", "{}", value)
        value = value.replace("\\", "")
    if not value.startswith("/"):
        value = "/" + value
    return value


def _extract_python_clients(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in PY_CLIENT_MOD.finditer(source):
        _emit_python_client(ctx, result, match, "python-http")
    if CLIENT_HINT.search(source):
        for match in PY_CLIENT_INST.finditer(source):
            _emit_python_client(ctx, result, match, "python-http")


def _emit_python_client(ctx: FileContext, result: Extraction, match: re.Match[str], client: str) -> None:
    verb = match.group("verb").lower()
    args = match.group("args") or ""
    url = first_string_arg(args)
    if not url:
        return
    method = verb.upper()
    if verb == "request":
        method_match = PY_REQUEST_METHOD.search(args)
        method = method_match.group("method") if method_match else "GET"
        # requests.request("GET", url) puts the URL second.
        strings = re.findall(r"""[fFrR]?[\"']([^\"']+)[\"']""", args)
        if strings and strings[0].upper() in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
            method = strings[0].upper()
            url = strings[1] if len(strings) > 1 else url
    emit_client(result, ctx, method, url, match.start(), client)


def _extract_celery(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not CELERY_HINT.search(source):
        return
    owner = file_id(ctx.repo, ctx.relative_path)
    task_names: dict[str, str] = {}
    for match in CELERY_TASK.finditer(source):
        func = match.group("name")
        args = match.group("args") or ""
        named = CELERY_NAME.search(args)
        if named and ("name=" in args.replace(" ", "") or args.strip().startswith(("'", '"'))):
            task = named.group("name")
        else:
            task = func
        task_names[func] = task
        add_rabbit_queue(
            result,
            owner,
            task,
            "consume",
            line_of(source, match.start()),
            {"broker": "celery", "task": task},
        )
    for match in CELERY_DELAY.finditer(source):
        raw = match.group("task").split(".")[-1]
        task = task_names.get(raw, raw)
        add_rabbit_queue(
            result,
            owner,
            task,
            "produce",
            line_of(source, match.start()),
            {"broker": "celery", "task": task},
        )
    for match in CELERY_SEND.finditer(source):
        add_rabbit_queue(
            result,
            owner,
            match.group("name"),
            "produce",
            line_of(source, match.start()),
            {"broker": "celery", "task": match.group("name")},
        )


def _extract_python_orm(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in PY_TABLENAME.finditer(source):
        emit_table(result, ctx, match.group("table"), match.start(), "sqlalchemy")
    if "models.Model" not in source and "django.db" not in source:
        return
    for match in DJANGO_MODEL.finditer(source):
        class_name = match.group("name")
        window = source[match.end() : match.end() + 800]
        table_match = DJANGO_DB_TABLE.search(window)
        table = table_match.group("table") if table_match else class_name.lower()
        index = match.start() if not table_match else match.end() + table_match.start()
        emit_table(result, ctx, table, index, "django")


def _extract_python_sql(ctx: FileContext) -> Extraction:
    source = ctx.source
    snippets: list[tuple[str, int]] = []
    for pattern in (SQLALCHEMY_EXECUTE, TEXT_SQL):
        for match in pattern.finditer(source):
            sql = first_string_arg(match.group("sql")) or match.group("sql")
            snippets.append((sql, line_of(source, match.start())))
    return emit_sql_snippets(ctx, snippets)
