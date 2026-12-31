"""Spring Cloud Stream binding and StreamBridge extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.jvm.config import _flatten, _flatten_yaml, _parse_properties
from crossgraph.extract.messaging.emit import (
    add_kafka,
    add_rabbit_exchange,
    add_rabbit_queue,
    line_of,
)
from crossgraph.ids import file_id

CONFIG_NAMES = (
    "application.properties",
    "application.yml",
    "application.yaml",
)
CONFIG_DIRS = (
    Path("."),
    Path("src/main/resources"),
    Path("src/main/resources/config"),
    Path("config"),
)
BINDING_KEY = re.compile(
    r"""^spring\.cloud\.stream\.bindings\.(?P<name>[^.]+)\.(?P<attr>.+)$""",
)
STREAM_BRIDGE = re.compile(
    r"""StreamBridge\b[^;\n]{0,80}\.send\s*\(\s*[\"'](?P<target>[^\"']+)[\"']"""
    r"""|(?:streamBridge|bridge)\s*\.\s*send\s*\(\s*[\"'](?P<target2>[^\"']+)[\"']""",
)
SCS_HINT = re.compile(
    r"spring\.cloud\.stream|StreamBridge|EnableBinding|@StreamListener|"
    r"java\.util\.function\.(?:Consumer|Supplier|Function)|"
    r"\b(?:Consumer|Supplier|Function)\s*<"
)
STREAM_LISTENER = re.compile(
    r"""@StreamListener\s*\(\s*(?:(?:value|target)\s*=\s*)?[\"'](?P<binding>[^\"']+)[\"']"""
)
FUNCTION_BEAN = re.compile(
    r"""(?:public|protected|private)?\s*(?:Consumer|Supplier|Function)\s*<[^;{]+>\s+(?P<name>[A-Za-z_][\w]*)\s*\("""
)


@dataclass(frozen=True, slots=True)
class StreamBinding:
    name: str
    destination: str
    binder: str  # kafka | rabbit
    role: str  # produce | consume | unknown
    routing_key: str = ""


def extract_spring_cloud_stream(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    name = ctx.path.name.lower()
    is_config = _is_scs_config_file(name, source)
    bindings = load_stream_bindings(ctx.repo_root)
    is_code = ctx.language in {"java", "kotlin"} and (
        bool(SCS_HINT.search(source)) or bool(bindings)
    )
    if not is_config and not is_code:
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    if is_config:
        file_bindings = bindings_from_text(source, suffix=ctx.path.suffix.lower())
        for binding in file_bindings.values():
            _emit_binding(result, owner, binding, line=1)
        bindings = {**bindings, **file_bindings}
    if is_code:
        mentioned = _mentioned_bindings(source, bindings)
        emit_all = bool(SCS_HINT.search(source)) and not mentioned
        for binding in mentioned or (list(bindings.values()) if emit_all else []):
            _emit_binding(result, owner, binding, line=1)
        for match in STREAM_LISTENER.finditer(source):
            binding = bindings.get(match.group("binding"))
            line = line_of(source, match.start())
            if binding is None:
                add_kafka(
                    result,
                    owner,
                    match.group("binding"),
                    "consume",
                    line,
                    extra={"framework": "spring-cloud-stream", "via": "StreamListener"},
                )
                continue
            consumed = StreamBinding(
                name=binding.name,
                destination=binding.destination,
                binder=binding.binder,
                role="consume",
                routing_key=binding.routing_key,
            )
            _emit_binding(
                result,
                owner,
                consumed,
                line=line,
                extra={"framework": "spring-cloud-stream", "via": "StreamListener"},
            )
        for match in STREAM_BRIDGE.finditer(source):
            target = match.group("target") or match.group("target2") or ""
            line = line_of(source, match.start())
            binding = bindings.get(target)
            if binding is not None:
                produced = StreamBinding(
                    name=binding.name,
                    destination=binding.destination,
                    binder=binding.binder,
                    role="produce",
                    routing_key=binding.routing_key,
                )
                _emit_binding(
                    result,
                    owner,
                    produced,
                    line=line,
                    extra={"framework": "spring-cloud-stream", "via": "StreamBridge"},
                )
                continue
            add_kafka(
                result,
                owner,
                target,
                "produce",
                line,
                extra={"framework": "spring-cloud-stream", "via": "StreamBridge"},
            )
    return result


def load_stream_bindings(repo_root: Path) -> dict[str, StreamBinding]:
    values: dict[str, str] = {}
    for directory in CONFIG_DIRS:
        for name in CONFIG_NAMES:
            path = repo_root / directory / name
            if path.is_file():
                values.update(_read_config(path))
        if directory.is_dir():
            for path in sorted(directory.glob("application-*.yml")):
                values.update(_read_config(path))
            for path in sorted(directory.glob("application-*.yaml")):
                values.update(_read_config(path))
            for path in sorted(directory.glob("application-*.properties")):
                values.update(_read_config(path))
    return bindings_from_values(values)


def bindings_from_text(source: str, *, suffix: str) -> dict[str, StreamBinding]:
    if suffix in {".yml", ".yaml"}:
        values = _flatten_yaml(source)
    elif suffix == ".properties":
        values = _parse_properties(source)
    else:
        try:
            data = yaml.safe_load(source) or {}
        except yaml.YAMLError:
            data = {}
        values = {}
        if isinstance(data, dict):
            _flatten(data, "", values)
        else:
            values = _parse_properties(source)
    return bindings_from_values(values)


def bindings_from_values(values: dict[str, str]) -> dict[str, StreamBinding]:
    grouped: dict[str, dict[str, str]] = {}
    default_binder = (values.get("spring.cloud.stream.default-binder") or "kafka").lower()
    for key, value in values.items():
        match = BINDING_KEY.match(key)
        if match:
            grouped.setdefault(match.group("name"), {})[match.group("attr")] = value
            continue
        # Rabbit routing keys live under spring.cloud.stream.rabbit.bindings.<name>.*
        parts = key.split(".")
        if len(parts) >= 7 and parts[:5] == ["spring", "cloud", "stream", "rabbit", "bindings"]:
            grouped.setdefault(parts[5], {})[f"rabbit.{'.'.join(parts[6:])}"] = value
    bindings: dict[str, StreamBinding] = {}
    for name, attrs in grouped.items():
        destination = attrs.get("destination") or name
        binder = _normalize_binder(attrs.get("binder") or default_binder)
        role = _binding_role(name, attrs)
        routing = (
            attrs.get("rabbit.producer.routing-key-expression")
            or attrs.get("rabbit.producer.routingKeyExpression")
            or attrs.get("producer.routing-key-expression")
            or ""
        )
        routing = routing.strip().strip("'\"")
        bindings[name] = StreamBinding(
            name=name,
            destination=destination,
            binder=binder,
            role=role,
            routing_key=routing,
        )
    return bindings


def _emit_binding(
    result: Extraction,
    owner: str,
    binding: StreamBinding,
    *,
    line: int,
    extra: dict | None = None,
) -> None:
    payload = {
        "framework": "spring-cloud-stream",
        "binding": binding.name,
        "binder": binding.binder,
    }
    if extra:
        payload.update(extra)
    roles = [binding.role] if binding.role in {"produce", "consume"} else ["produce"]
    for role in roles:
        if binding.binder == "rabbit":
            add_rabbit_exchange(
                result,
                owner,
                binding.destination,
                role,
                line,
                extra={**payload, "routing_key": binding.routing_key},
            )
            if role == "consume":
                add_rabbit_queue(
                    result,
                    owner,
                    binding.destination,
                    "consume",
                    line,
                    extra=payload,
                )
            continue
        add_kafka(result, owner, binding.destination, role, line, extra=payload)


def _mentioned_bindings(source: str, bindings: dict[str, StreamBinding]) -> list[StreamBinding]:
    names = {match.group("name") for match in FUNCTION_BEAN.finditer(source)}
    names.update(match.group("binding") for match in STREAM_LISTENER.finditer(source))
    if not names:
        return []
    found: list[StreamBinding] = []
    for binding in bindings.values():
        if binding.name in names or any(
            binding.name == name
            or binding.name.startswith(f"{name}-in")
            or binding.name.startswith(f"{name}-out")
            for name in names
        ):
            found.append(binding)
    return found


def _binding_role(name: str, attrs: dict[str, str]) -> str:
    lowered = name.lower()
    if "-in-" in lowered or lowered.endswith("-in") or lowered in {"input", "in"}:
        return "consume"
    if "-out-" in lowered or lowered.endswith("-out") or lowered in {"output", "out"}:
        return "produce"
    if attrs.get("group") or attrs.get("consumer.concurrency"):
        return "consume"
    return "unknown"


def _normalize_binder(value: str) -> str:
    lowered = value.lower()
    if "rabbit" in lowered:
        return "rabbit"
    return "kafka"


def _is_scs_config_file(name: str, source: str) -> bool:
    if name in CONFIG_NAMES or (
        name.startswith("application-") and name.endswith((".yml", ".yaml", ".properties"))
    ):
        lowered = source.lower()
        return "spring.cloud.stream" in lowered or (
            "spring:" in lowered and "cloud:" in lowered and "stream:" in lowered
        )
    return "spring.cloud.stream.bindings" in source or "bindings:" in source


def _read_config(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in {".yml", ".yaml"}:
        return _flatten_yaml(text)
    return _parse_properties(text)
