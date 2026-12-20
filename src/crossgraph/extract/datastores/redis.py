"""Redis / cache extractors for Java, Kotlin, Python, JS/TS, Go, and C#."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.datastores.emit import add_redis, line_of
from crossgraph.extract.datastores.keys import (
    call_args_at,
    collect_string_bindings,
    first_stringish_arg,
    resolve_key_expr,
)
from crossgraph.ids import file_id

REDIS_HINT = re.compile(
    r"""redis|RedisTemplate|StringRedisTemplate|Redisson|Jedis|Lettuce|ioredis|go-redis|StackExchange\.Redis|@Cacheable|@CachePut|@CacheEvict""",
    re.IGNORECASE,
)

CACHE_ANNOTATION = re.compile(
    r"""@(?P<ann>Cacheable|CachePut|CacheEvict)\s*(?:\((?P<args>[\s\S]*?)\))?""",
)

REDIS_CALL = re.compile(
    r"""(?P<recv>(?:[A-Za-z_][\w]*\s*\.\s*)*[A-Za-z_][\w]*)"""
    r"""(?:\s*\.\s*(?P<ops>opsFor(?:Value|Hash|List|Set|ZSet)\s*\(\s*\)))?"""
    r"""\s*\.\s*(?P<method>get|set|hget|hset|hGet|hSet|delete|del|publish|subscribe|"""
    r"""convertAndSend|opsForValue|opsForHash|getBucket|getMap|getTopic|"""
    r"""StringGet|StringSet|HashGet|HashSet|KeyDelete|Publish|Subscribe|"""
    r"""Get|Set|HGet|HSet|Del|Delete|PublishAsync|SubscribeAsync|"""
    r"""xadd|xread|XAdd|XRead)\s*\(""",
)

REDIS_METHODS_READ = {
    "get",
    "hget",
    "stringget",
    "hashget",
    "xread",
}
REDIS_METHODS_WRITE = {
    "set",
    "hset",
    "delete",
    "del",
    "stringset",
    "hashset",
    "keydelete",
    "xadd",
}
REDIS_METHODS_PUBLISH = {"publish", "convertandsend", "publishasync"}
REDIS_METHODS_SUBSCRIBE = {"subscribe", "subscribeasync"}
REDISSON_STRUCT = {"getbucket", "getmap", "gettopic"}

REDIS_RECEIVERS = {
    "redis",
    "rdb",
    "r",
    "jedis",
    "lettuce",
    "redistemplate",
    "stringredistemplate",
    "template",
    "cache",
    "client",
    "conn",
    "connection",
    "db",
    "redisson",
    "commands",
    "sync",
    "async",
    "reactive",
    "sub",
    "subscriber",
    "mux",
    "multiplexer",
}

NON_REDIS_RECEIVERS = {
    "json",
    "os",
    "sys",
    "dict",
    "map",
    "list",
    "request",
    "response",
    "headers",
    "params",
    "query",
    "config",
    "settings",
    "payload",
    "data",
    "body",
    "row",
    "item",
    "obj",
    "kwargs",
    "args",
}


def extract_redis(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    cache_hit = bool(CACHE_ANNOTATION.search(source))
    if not REDIS_HINT.search(source) and not cache_hit:
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    bindings = collect_string_bindings(source)
    extra_base = {"store": "redis"}

    for match in CACHE_ANNOTATION.finditer(source):
        names = _cache_names(match.group("args") or "", bindings)
        role = "read" if match.group("ann") == "Cacheable" else "write"
        line = line_of(source, match.start())
        for name in names:
            add_redis(
                result,
                owner,
                name,
                role,
                line,
                extra={**extra_base, "framework": "spring-cache", "annotation": match.group("ann")},
            )

    if not REDIS_HINT.search(source):
        return result

    skip_go_ctx = ctx.language == "go"
    for match in REDIS_CALL.finditer(source):
        method = match.group("method")
        method_l = method.lower()
        recv = re.sub(r"\s+", "", match.group("recv") or "")
        recv_leaf = recv.split(".")[-1].lower()
        if method_l in {"opsforvalue", "opsforhash"}:
            continue
        if not _looks_like_redis_receiver(recv_leaf, method_l, source):
            continue
        open_paren = match.end() - 1
        args = call_args_at(source, open_paren)
        line = line_of(source, match.start())
        extra = {**extra_base, "method": method}

        if method_l in REDISSON_STRUCT:
            key = first_stringish_arg(args, bindings=bindings, channel=method_l == "gettopic")
            if not key:
                continue
            if method_l == "gettopic":
                role = _topic_role(source, match.end())
                add_redis(result, owner, key, role, line, extra=extra)
            else:
                add_redis(result, owner, key, "read", line, extra=extra)
                if _nearby_write(source, match.end()):
                    add_redis(result, owner, key, "write", line, extra=extra)
            continue

        channel = method_l in REDIS_METHODS_PUBLISH or method_l in REDIS_METHODS_SUBSCRIBE
        key = first_stringish_arg(
            args,
            skip_context=skip_go_ctx,
            bindings=bindings,
            channel=channel,
            names=("key", "name", "channel", "destination"),
        )
        if not key:
            continue
        if method_l in REDIS_METHODS_READ:
            role = "read"
        elif method_l in REDIS_METHODS_WRITE:
            role = "write"
        elif method_l in REDIS_METHODS_PUBLISH:
            role = "publish"
        elif method_l in REDIS_METHODS_SUBSCRIBE:
            role = "subscribe"
        else:
            continue
        add_redis(result, owner, key, role, line, extra=extra)
    return result


def _looks_like_redis_receiver(recv_leaf: str, method: str, source: str) -> bool:
    if method in {
        "stringget",
        "stringset",
        "hashget",
        "hashset",
        "keydelete",
        "convertandsend",
        "getbucket",
        "getmap",
        "gettopic",
        "xadd",
        "xread",
        "hget",
        "hset",
        "publish",
        "subscribe",
        "publishasync",
        "subscribeasync",
    }:
        return True
    if recv_leaf in NON_REDIS_RECEIVERS:
        return False
    if recv_leaf in REDIS_RECEIVERS:
        return True
    if "redis" in recv_leaf or "jedis" in recv_leaf or "lettuce" in recv_leaf:
        return True
    # File already matched a Redis hint, so generic get/set/del on a client-like
    # receiver is treated as a Redis call.
    return bool(REDIS_HINT.search(source))


def _cache_names(args: str, bindings: dict[str, str]) -> list[str]:
    names: list[str] = []
    if not args.strip():
        return names
    for match in re.finditer(
        r"""(?:(?:value|cacheNames)\s*=\s*)?(?:\{\s*)?(?P<expr>(?:\"[^\"]+\"|'[^']+'|`[^`]+`))""",
        args,
    ):
        key = resolve_key_expr(match.group("expr"), bindings=bindings)
        if key:
            names.append(key)
    # Deduplicate while preserving order.
    unique: list[str] = []
    seen: set[str] = set()
    for name in names:
        if name not in seen:
            seen.add(name)
            unique.append(name)
    return unique


def _topic_role(source: str, index: int) -> str:
    window = source[index : index + 180].lower()
    if "publish" in window:
        return "publish"
    if "subscribe" in window or "listener" in window or "addlistener" in window:
        return "subscribe"
    return "subscribe"


def _nearby_write(source: str, index: int) -> bool:
    window = source[index : index + 160].lower()
    return any(token in window for token in (".set", ".put", ".delete", ".remove", ".fastput"))
