"""AsyncAPI 2.x / 3.x contract extraction."""

from __future__ import annotations

from typing import Any

import yaml

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.messaging.emit import (
    add_kafka,
    add_nats,
    add_rabbit_queue,
    add_sns,
    add_sqs,
)
from crossgraph.ids import file_id

ASYNCAPI_NAMES = {"asyncapi.yaml", "asyncapi.yml", "asyncapi.json"}


def extract_asyncapi(ctx: FileContext) -> Extraction:
    result = Extraction()
    name = ctx.path.name.lower()
    if name not in ASYNCAPI_NAMES and not name.startswith("asyncapi") and "asyncapi" not in ctx.source[:200].lower():
        return result
    spec = _load_spec(ctx.source)
    if not isinstance(spec, dict) or "asyncapi" not in spec:
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    version = str(spec.get("asyncapi") or "")
    default_protocol = _default_protocol(spec)
    extra = {"framework": "asyncapi", "version": version}
    channels = spec.get("channels") or {}
    if not isinstance(channels, dict):
        return result
    if version.startswith("3"):
        _extract_v3(result, owner, spec, channels, default_protocol, extra)
    else:
        _extract_v2(result, owner, channels, default_protocol, extra)
    return result


def _extract_v2(
    result: Extraction,
    owner: str,
    channels: dict[str, Any],
    default_protocol: str,
    extra: dict,
) -> None:
    for channel_name, channel in channels.items():
        if not isinstance(channel, dict):
            continue
        address = str(channel.get("address") or channel_name)
        protocol = _channel_protocol(channel, default_protocol)
        if "publish" in channel:
            _emit(result, owner, protocol, address, "produce", extra)
        if "subscribe" in channel:
            _emit(result, owner, protocol, address, "consume", extra)
        if "publish" not in channel and "subscribe" not in channel:
            _emit(result, owner, protocol, address, "produce", extra)


def _extract_v3(
    result: Extraction,
    owner: str,
    spec: dict[str, Any],
    channels: dict[str, Any],
    default_protocol: str,
    extra: dict,
) -> None:
    resolved: dict[str, tuple[str, str]] = {}
    for channel_name, channel in channels.items():
        if not isinstance(channel, dict):
            continue
        address = str(channel.get("address") or channel_name)
        protocol = _channel_protocol(channel, default_protocol)
        resolved[channel_name] = (address, protocol)
        resolved[f"#/channels/{channel_name}"] = (address, protocol)
    operations = spec.get("operations") or {}
    used: set[str] = set()
    if isinstance(operations, dict):
        for operation in operations.values():
            if not isinstance(operation, dict):
                continue
            action = str(operation.get("action") or "").lower()
            role = "produce" if action in {"send", "publish"} else "consume"
            channel_ref = operation.get("channel")
            channel_name = _channel_ref_name(channel_ref)
            if channel_name and channel_name in resolved:
                address, protocol = resolved[channel_name]
            elif channel_name and f"#/channels/{channel_name}" in resolved:
                address, protocol = resolved[f"#/channels/{channel_name}"]
            else:
                continue
            used.add(address)
            _emit(result, owner, protocol, address, role, extra)
    for channel_name, channel in channels.items():
        if not isinstance(channel, dict):
            continue
        address = str(channel.get("address") or channel_name)
        if address in used:
            continue
        protocol = _channel_protocol(channel, default_protocol)
        _emit(result, owner, protocol, address, "produce", extra)


def _emit(
    result: Extraction,
    owner: str,
    protocol: str,
    address: str,
    role: str,
    extra: dict,
) -> None:
    protocol = protocol.lower()
    if protocol in {"amqp", "amqps", "rabbitmq", "rabbit"}:
        add_rabbit_queue(result, owner, address, role, 1, extra)
        return
    if protocol in {"nats", "nats-jetstream"}:
        add_nats(result, owner, address, role, 1, extra)
        return
    if protocol in {"sqs"}:
        add_sqs(result, owner, address, role, 1, extra)
        return
    if protocol in {"sns"}:
        if role == "produce":
            add_sns(result, owner, address, 1, extra)
        else:
            add_sqs(result, owner, address, "consume", 1, extra)
        return
    add_kafka(result, owner, address, role, 1, extra)


def _channel_protocol(channel: dict[str, Any], default: str) -> str:
    bindings = channel.get("bindings") or {}
    if isinstance(bindings, dict):
        for key in bindings:
            lowered = str(key).lower()
            if lowered in {"kafka", "amqp", "nats", "sqs", "sns", "rabbitmq"}:
                return lowered
    servers = channel.get("servers") or []
    if isinstance(servers, list):
        for server in servers:
            if isinstance(server, dict) and server.get("protocol"):
                return str(server["protocol"])
            if isinstance(server, str):
                return default
    return default


def _default_protocol(spec: dict[str, Any]) -> str:
    servers = spec.get("servers") or {}
    if isinstance(servers, dict):
        for server in servers.values():
            if isinstance(server, dict) and server.get("protocol"):
                return str(server["protocol"]).lower()
    if isinstance(servers, list):
        for server in servers:
            if isinstance(server, dict) and server.get("protocol"):
                return str(server["protocol"]).lower()
    default_content = str(spec.get("defaultContentType") or "")
    if "amqp" in default_content:
        return "amqp"
    return "kafka"


def _channel_ref_name(channel_ref: Any) -> str | None:
    if isinstance(channel_ref, str):
        return channel_ref.rsplit("/", 1)[-1]
    if isinstance(channel_ref, dict):
        ref = channel_ref.get("$ref")
        if isinstance(ref, str):
            return ref.rsplit("/", 1)[-1]
        if channel_ref.get("address"):
            return str(channel_ref["address"])
    return None


def _load_spec(source: str) -> Any:
    try:
        return yaml.safe_load(source)
    except yaml.YAMLError:
        return None
