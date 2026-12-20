"""MongoDB extractors for Java, Kotlin, Python, JS/TS, Go, and C#."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.datastores.emit import add_mongo, line_of
from crossgraph.extract.datastores.keys import (
    call_args_at,
    collect_string_bindings,
    resolve_key_expr,
)
from crossgraph.ids import file_id

MONGO_HINT = re.compile(
    r"""mongo|MongoTemplate|pymongo|motor|mongoose|mongodb|GetCollection|getCollection|get_collection""",
    re.IGNORECASE,
)

JAVA_DOCUMENT = re.compile(
    r"""@Document\s*\(\s*(?:(?:collection|value)\s*=\s*)?[\"'](?P<collection>[^\"']+)[\"']""",
)
JAVA_DOCUMENT_BARE = re.compile(
    r"""@Document\b(?!\s*\([^)]*indexName)""",
)
CLASS_NAME = re.compile(
    r"""(?:public\s+|internal\s+|data\s+)?(?:class|record)\s+(?P<name>[A-Za-z_][\w]*)""",
)
MONGO_TEMPLATE_CALL = re.compile(
    r"""(?:mongoTemplate|MongoTemplate|mongoOperations|MongoOperations)\s*\.\s*(?P<method>find|findOne|findAll|findById|save|insert|insertAll|updateFirst|updateMulti|upsert|remove|count|exists|aggregate)\s*\(""",
)
GET_COLLECTION = re.compile(
    r"""(?:getCollection|GetCollection|get_collection)\s*(?:<[^>]+>)?\s*\(\s*(?P<expr>[^)]+)\)""",
)
PY_SUBSCRIPT = re.compile(
    r"""(?:db|database|mongo|client)\s*\[\s*(?P<expr>(?:\"[^\"]+\"|'[^']+'))\s*\]\s*\.\s*(?P<method>find|find_one|insert_one|insert_many|update_one|update_many|replace_one|delete_one|delete_many|aggregate|count_documents|estimated_document_count)\s*\(""",
)
PY_ATTR = re.compile(
    r"""(?:db|database)\s*\.\s*(?P<collection>[A-Za-z_][\w]*)\s*\.\s*(?P<method>find|find_one|insert_one|insert_many|update_one|update_many|replace_one|delete_one|delete_many|aggregate|count_documents)\s*\(""",
)
MONGOOSE_MODEL = re.compile(
    r"""mongoose\.model\s*\(\s*(?P<args>[\s\S]*?)\)""",
)
MONGOOSE_SCHEMA = re.compile(
    r"""(?:collection\s*:\s*)[\"'`](?P<collection>[^\"'`]+)[\"'`]""",
)
JS_COLLECTION = re.compile(
    r"""\.collection\s*\(\s*(?P<expr>(?:\"[^\"]+\"|'[^']+'|`[^`]+`|[A-Za-z_][\w.]*))\s*\)""",
)
GO_COLLECTION = re.compile(
    r"""\.Collection\s*\(\s*(?P<expr>(?:\"[^\"]+\"|'[^']+'|[A-Za-z_][\w.]*))\s*\)""",
)

READ_METHODS = {
    "find",
    "findone",
    "findall",
    "findbyid",
    "find_one",
    "count",
    "exists",
    "aggregate",
    "count_documents",
    "estimated_document_count",
}
WRITE_METHODS = {
    "save",
    "insert",
    "insertall",
    "insert_one",
    "insert_many",
    "updatefirst",
    "updatemulti",
    "upsert",
    "update_one",
    "update_many",
    "replace_one",
    "remove",
    "delete_one",
    "delete_many",
}


def extract_mongo(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if not MONGO_HINT.search(source) and "@Document" not in source:
        return result
    # Spring Data Elasticsearch also uses @Document(indexName=...); skip those files
    # unless they also mention Mongo.
    if "@Document" in source and "indexName" in source and not MONGO_HINT.search(source):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    bindings = collect_string_bindings(source)
    extra = {"store": "mongo"}

    for match in JAVA_DOCUMENT.finditer(source):
        collection = match.group("collection")
        line = line_of(source, match.start())
        add_mongo(result, owner, collection, "read", line, extra={**extra, "mapping": True})
        add_mongo(result, owner, collection, "write", line, extra={**extra, "mapping": True})

    if ctx.language in {"java", "kotlin"} and "@Document" in source and "indexName" not in source:
        for match in JAVA_DOCUMENT_BARE.finditer(source):
            window = source[match.start() : match.start() + 400]
            if "collection" in window.split("{", 1)[0]:
                continue
            class_match = CLASS_NAME.search(source[match.end() : match.end() + 400])
            if not class_match:
                continue
            collection = class_match.group("name")
            collection = collection[:1].lower() + collection[1:]
            line = line_of(source, match.start())
            add_mongo(result, owner, collection, "read", line, extra={**extra, "mapping": True})
            add_mongo(result, owner, collection, "write", line, extra={**extra, "mapping": True})

    for match in MONGO_TEMPLATE_CALL.finditer(source):
        args = call_args_at(source, match.end() - 1)
        collection = ""
        if args:
            collection = resolve_key_expr(args[-1], bindings=bindings)
        if not collection:
            continue
        role = "write" if match.group("method").lower() in WRITE_METHODS else "read"
        add_mongo(
            result,
            owner,
            collection,
            role,
            line_of(source, match.start()),
            extra={**extra, "method": match.group("method")},
        )

    for match in GET_COLLECTION.finditer(source):
        collection = resolve_key_expr(match.group("expr"), bindings=bindings)
        if not collection:
            continue
        role = _role_after(source, match.end())
        add_mongo(result, owner, collection, role, line_of(source, match.start()), extra=extra)

    if ctx.language == "python":
        for match in PY_SUBSCRIPT.finditer(source):
            collection = resolve_key_expr(match.group("expr"), bindings=bindings)
            role = "write" if match.group("method") in WRITE_METHODS else "read"
            add_mongo(
                result,
                owner,
                collection,
                role,
                line_of(source, match.start()),
                extra={**extra, "method": match.group("method")},
            )
        if MONGO_HINT.search(source):
            for match in PY_ATTR.finditer(source):
                collection = match.group("collection")
                if collection in {"client", "admin"}:
                    continue
                role = "write" if match.group("method") in WRITE_METHODS else "read"
                add_mongo(
                    result,
                    owner,
                    collection,
                    role,
                    line_of(source, match.start()),
                    extra={**extra, "method": match.group("method")},
                )

    if ctx.language in {"javascript", "typescript", "tsx"}:
        for match in MONGOOSE_MODEL.finditer(source):
            args = call_args_at(source, source.find("(", match.start()))
            collection = ""
            if len(args) >= 3:
                collection = resolve_key_expr(args[2], bindings=bindings)
            elif len(args) >= 1:
                model_name = resolve_key_expr(args[0], bindings=bindings)
                collection = _mongoose_default_collection(model_name)
            if collection:
                line = line_of(source, match.start())
                add_mongo(result, owner, collection, "read", line, extra={**extra, "mapping": True})
                add_mongo(result, owner, collection, "write", line, extra={**extra, "mapping": True})
        if "Schema" in source or "mongoose" in source:
            for match in MONGOOSE_SCHEMA.finditer(source):
                collection = match.group("collection")
                line = line_of(source, match.start())
                add_mongo(result, owner, collection, "read", line, extra={**extra, "mapping": True})
                add_mongo(result, owner, collection, "write", line, extra={**extra, "mapping": True})
        for match in JS_COLLECTION.finditer(source):
            collection = resolve_key_expr(match.group("expr"), bindings=bindings)
            if not collection:
                continue
            role = _role_after(source, match.end())
            add_mongo(result, owner, collection, role, line_of(source, match.start()), extra=extra)

    if ctx.language == "go":
        for match in GO_COLLECTION.finditer(source):
            collection = resolve_key_expr(match.group("expr"), bindings=bindings)
            if not collection:
                continue
            role = _role_after(source, match.end())
            add_mongo(result, owner, collection, role, line_of(source, match.start()), extra=extra)

    return result


def _role_after(source: str, index: int) -> str:
    window = source[index : index + 200].lower()
    write_at = min(
        (window.find(token) for token in ("insert", "update", "delete", "replace", "save", "remove") if token in window),
        default=-1,
    )
    read_at = min(
        (window.find(token) for token in ("find", "aggregate", "count", "watch") if token in window),
        default=-1,
    )
    if write_at >= 0 and (read_at < 0 or write_at < read_at):
        return "write"
    return "read"


def _mongoose_default_collection(model_name: str) -> str:
    if not model_name:
        return ""
    lowered = model_name[:1].lower() + model_name[1:]
    if lowered.endswith("y") and len(lowered) > 1 and lowered[-2] not in "aeiou":
        return lowered[:-1] + "ies"
    if lowered.endswith("s"):
        return lowered
    return lowered + "s"
