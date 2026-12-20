"""Avro (.avsc / .avdl) and JSON Schema parsers plus code-side schema uses."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.contracts.emit import (
    avro_key,
    define_schema_type,
    json_key,
    line_of,
    use_schema_type,
)

AVRO_SUFFIXES = {".avsc", ".avdl"}
JSON_SCHEMA_DRAFTS = (
    "json-schema.org/draft-04",
    "json-schema.org/draft-07",
    "json-schema.org/draft/2019-09",
    "json-schema.org/draft/2020-12",
    "json-schema.org/schema",
)
CODE_LANGUAGES = {"java", "kotlin", "python", "javascript", "typescript", "tsx", "go", "csharp"}
AVRO_HINT = re.compile(
    r"SpecificRecord|GenericRecord|SpecificRecordBase|KafkaAvro|avro|Avro|\.avsc|Schema\.Parser",
)
JSON_SCHEMA_HINT = re.compile(r"jsonschema|JsonSchema|ajv|\$schema|schema\.json", re.IGNORECASE)
KAFKA_HINT = re.compile(
    r"KafkaTemplate|@KafkaListener|KafkaProducer|KafkaConsumer|producer\.send|kafkaTemplate",
)
IMPORT_JAVA = re.compile(
    r"^\s*import\s+(?:static\s+)?(?P<name>[\w.]+)\s*;",
    re.MULTILINE,
)
IMPORT_PY = re.compile(
    r"^\s*(?:from\s+(?P<mod>[\w.]+)\s+import\s+(?P<names>[^#\n]+)|import\s+(?P<imp>[\w.]+))",
    re.MULTILINE,
)
IMPORT_TS = re.compile(
    r"""(?:import|from)\s+(?:type\s+)?(?:\{[^}]+\}|[A-Za-z_][\w]*)\s+from\s+[\"'](?P<mod>[^\"']+)[\"']"""
    r"""|import\s+[\"'](?P<side>[^\"']+)[\"']""",
)
IMPORT_GO = re.compile(r"""^\s*(?:import\s+)?(?:[\w.]+\s+)?[\"'](?P<mod>[^\"']+)[\"']""", re.MULTILINE)
PASCAL = re.compile(r"\b([A-Z][A-Za-z0-9]+)\b")
AVDL_NAMESPACE = re.compile(r"""@namespace\s*\(\s*[\"']([^\"']+)[\"']\s*\)""")
AVDL_PROTOCOL = re.compile(r"\bprotocol\s+([A-Za-z_][\w]*)\s*\{")
AVDL_RECORD = re.compile(
    r"\b(?:record|error|enum|fixed)\s+([A-Za-z_][\w]*)\s*(?:\([^)]*\))?\s*\{",
)
SKIP_TYPE_NAMES = {
    "String",
    "Integer",
    "Boolean",
    "Long",
    "Double",
    "Float",
    "Object",
    "Override",
    "Autowired",
    "Service",
    "Component",
    "KafkaTemplate",
    "KafkaListener",
    "KafkaProducer",
    "KafkaConsumer",
    "ProducerRecord",
    "ConsumerRecord",
    "SpecificRecord",
    "GenericRecord",
    "SpecificRecordBase",
    "List",
    "Map",
    "Set",
    "Optional",
    "Void",
    "Exception",
    "RuntimeException",
}


def is_avro_file(path: Path) -> bool:
    return path.suffix.lower() in AVRO_SUFFIXES


def is_json_schema_file(path: Path, source: str = "") -> bool:
    name = path.name.lower()
    if name.endswith(".schema.json"):
        return True
    if path.suffix.lower() != ".json":
        return False
    head = source[:4000] if source else ""
    return '"$schema"' in head or "'$schema'" in head


def extract_avro(ctx: FileContext) -> Extraction:
    result = Extraction()
    suffix = ctx.path.suffix.lower()
    if suffix == ".avdl":
        _extract_avdl(ctx, result)
        return result
    if suffix != ".avsc" and not ctx.path.name.lower().endswith(".avsc"):
        return result
    payload = _load_json(ctx.source)
    if payload is None:
        return result
    _extract_avro_value(ctx, result, payload, default_namespace="")
    return result


def extract_json_schema(ctx: FileContext) -> Extraction:
    result = Extraction()
    payload = _load_json(ctx.source)
    if not isinstance(payload, dict):
        return result
    schema_uri = str(payload.get("$schema") or "")
    if not schema_uri and not ctx.path.name.lower().endswith(".schema.json"):
        return result
    ident = str(payload.get("$id") or payload.get("id") or payload.get("title") or ctx.path.stem)
    extra = {
        "schema_kind": "jsonschema",
        "schema_uri": schema_uri,
        "draft": _draft_name(schema_uri),
        "title": str(payload.get("title") or ""),
        "id": str(payload.get("$id") or payload.get("id") or ""),
        "properties": sorted((payload.get("properties") or {}).keys())
        if isinstance(payload.get("properties"), dict)
        else [],
    }
    define_schema_type(
        result,
        ctx,
        json_key(ident),
        name=str(payload.get("title") or ident),
        extra=extra,
    )
    _walk_json_schema_refs(ctx, result, payload, owner_key=json_key(ident))
    return result


def extract_schema_code(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in CODE_LANGUAGES:
        return result
    source = ctx.source
    hinted = bool(AVRO_HINT.search(source) or JSON_SCHEMA_HINT.search(source) or KAFKA_HINT.search(source))
    if not hinted and ".avsc" not in source and "schema.json" not in source:
        return result
    names = _candidate_type_names(ctx)
    extra_base = {
        "from_code": True,
        "kafka": bool(KAFKA_HINT.search(source)),
        "avro": bool(AVRO_HINT.search(source)),
    }
    for fqcn, simple in names:
        if simple in SKIP_TYPE_NAMES:
            continue
        namespace = fqcn.rsplit(".", 1)[0] if "." in fqcn else ""
        key = avro_key(namespace, simple) if namespace else avro_key("", simple)
        use_schema_type(
            result,
            ctx,
            key,
            name=simple,
            extra={**extra_base, "type_name": simple, "fqcn": fqcn, "provisional": not bool(namespace)},
        )
        if namespace:
            # Also record the simple-name alias so the linker can match generated DTOs.
            use_schema_type(
                result,
                ctx,
                avro_key("", simple),
                name=simple,
                extra={**extra_base, "type_name": simple, "fqcn": fqcn, "provisional": True},
            )
    return result


def _extract_avro_value(
    ctx: FileContext,
    result: Extraction,
    payload: Any,
    *,
    default_namespace: str,
) -> None:
    if isinstance(payload, list):
        for item in payload:
            _extract_avro_value(ctx, result, item, default_namespace=default_namespace)
        return
    if isinstance(payload, str):
        _use_avro_ref(ctx, result, payload, default_namespace)
        return
    if not isinstance(payload, dict):
        return
    kind = str(payload.get("type") or "")
    name = str(payload.get("name") or "").strip()
    namespace = str(payload.get("namespace") or default_namespace or "").strip()
    if kind in {"record", "enum", "fixed", "error"} and name:
        extra = {
            "schema_kind": "avro",
            "avro_type": kind,
            "namespace": namespace,
            "type_name": name,
            "fields": [
                str(field.get("name"))
                for field in payload.get("fields") or []
                if isinstance(field, dict) and field.get("name")
            ],
        }
        define_schema_type(
            result,
            ctx,
            avro_key(namespace, name),
            name=name,
            line=_line_of_name(ctx.source, name),
            extra=extra,
        )
        for field in payload.get("fields") or []:
            if isinstance(field, dict):
                _extract_avro_value(
                    ctx,
                    result,
                    field.get("type"),
                    default_namespace=namespace,
                )
        return
    if kind == "array":
        _extract_avro_value(ctx, result, payload.get("items"), default_namespace=default_namespace)
        return
    if kind == "map":
        _extract_avro_value(ctx, result, payload.get("values"), default_namespace=default_namespace)
        return
    nested_type = payload.get("type")
    if nested_type is not None and nested_type is not payload:
        _extract_avro_value(ctx, result, nested_type, default_namespace=default_namespace)


def _use_avro_ref(ctx: FileContext, result: Extraction, ref: str, default_namespace: str) -> None:
    value = ref.strip()
    if not value or value in {
        "null",
        "boolean",
        "int",
        "long",
        "float",
        "double",
        "bytes",
        "string",
    }:
        return
    if "." in value:
        namespace, name = value.rsplit(".", 1)
    else:
        namespace, name = default_namespace, value
    use_schema_type(
        result,
        ctx,
        avro_key(namespace, name),
        name=name,
        extra={"schema_kind": "avro", "ref": value},
    )


def _extract_avdl(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    namespace_match = AVDL_NAMESPACE.search(source)
    namespace = namespace_match.group(1) if namespace_match else ""
    protocol = AVDL_PROTOCOL.search(source)
    protocol_name = protocol.group(1) if protocol else ""
    if protocol_name:
        define_schema_type(
            result,
            ctx,
            avro_key(namespace, protocol_name),
            name=protocol_name,
            extra={"schema_kind": "avro", "avro_type": "protocol", "namespace": namespace},
        )
    for match in AVDL_RECORD.finditer(source):
        name = match.group(1)
        define_schema_type(
            result,
            ctx,
            avro_key(namespace, name),
            name=name,
            line=line_of(source, match.start()),
            extra={
                "schema_kind": "avro",
                "avro_type": "record",
                "namespace": namespace,
                "protocol": protocol_name,
            },
        )
        body = _block_body(source, match.end() - 1)
        for ref in PASCAL.findall(body):
            if ref == name or ref in SKIP_TYPE_NAMES:
                continue
            use_schema_type(
                result,
                ctx,
                avro_key(namespace, ref),
                name=ref,
                extra={"schema_kind": "avro", "from": name},
            )


def _walk_json_schema_refs(
    ctx: FileContext,
    result: Extraction,
    payload: Any,
    *,
    owner_key: str,
) -> None:
    if isinstance(payload, list):
        for item in payload:
            _walk_json_schema_refs(ctx, result, item, owner_key=owner_key)
        return
    if not isinstance(payload, dict):
        return
    ref = payload.get("$ref")
    if isinstance(ref, str) and ref.strip():
        target = _json_schema_ref_key(ref, fallback=owner_key)
        if target:
            use_schema_type(
                result,
                ctx,
                target,
                name=target.split(":")[-1],
                extra={"schema_kind": "jsonschema", "ref": ref, "from": owner_key},
            )
    for value in payload.values():
        if isinstance(value, (dict, list)):
            _walk_json_schema_refs(ctx, result, value, owner_key=owner_key)


def _json_schema_ref_key(ref: str, fallback: str) -> str:
    value = ref.strip()
    if value.startswith("#"):
        leaf = value.rstrip("/").split("/")[-1]
        if leaf and leaf not in {"definitions", "$defs", "#"}:
            return json_key(leaf)
        return fallback
    ident = value.split("#", 1)[0]
    if ident.endswith(".schema.json"):
        ident = Path(ident).name[: -len(".schema.json")]
    elif ident.endswith(".json"):
        ident = Path(ident).stem
    return json_key(ident or fallback.split(":")[-1])


def _candidate_type_names(ctx: FileContext) -> list[tuple[str, str]]:
    source = ctx.source
    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(fqcn: str) -> None:
        simple = fqcn.split(".")[-1].strip()
        if not simple or simple in seen or simple in SKIP_TYPE_NAMES:
            return
        if not simple[0].isupper():
            return
        seen.add(simple)
        found.append((fqcn, simple))

    if ctx.language in {"java", "kotlin"}:
        for match in IMPORT_JAVA.finditer(source):
            add(match.group("name"))
    if ctx.language == "python":
        for match in IMPORT_PY.finditer(source):
            if match.group("mod") and match.group("names"):
                for part in match.group("names").split(","):
                    name = part.strip().split(" as ")[0].strip()
                    if name and name != "*":
                        add(f"{match.group('mod')}.{name}")
            elif match.group("imp"):
                add(match.group("imp"))
    if ctx.language in {"javascript", "typescript", "tsx"}:
        for match in re.finditer(r"\b([A-Z][A-Za-z0-9]+)\b", source):
            add(match.group(1))
    if ctx.language in {"java", "kotlin", "csharp", "go"}:
        for match in PASCAL.finditer(source):
            add(match.group(1))
    return found


def _block_body(source: str, brace_index: int) -> str:
    if brace_index < 0 or brace_index >= len(source) or source[brace_index] != "{":
        return ""
    depth = 0
    for index in range(brace_index, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[brace_index + 1 : index]
    return source[brace_index + 1 :]


def _load_json(source: str) -> Any:
    try:
        return json.loads(source)
    except json.JSONDecodeError:
        return None


def _draft_name(schema_uri: str) -> str:
    lowered = schema_uri.lower()
    for draft in JSON_SCHEMA_DRAFTS:
        if draft in lowered:
            return draft.rsplit("/", 1)[-1]
    return schema_uri


def _line_of_name(source: str, name: str) -> int | None:
    index = source.find(f'"{name}"')
    if index < 0:
        index = source.find(name)
    if index < 0:
        return None
    return line_of(source, index)
