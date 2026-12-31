"""Load MicroProfile / SmallRye messaging channel mappings from repo config."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CONFIG_NAMES = (
    "application.properties",
    "application.yml",
    "application.yaml",
    "microprofile-config.properties",
)
CONFIG_DIRS = (
    Path("."),
    Path("src/main/resources"),
    Path("src/main/resources/META-INF"),
    Path("META-INF"),
)


@dataclass(frozen=True, slots=True)
class ChannelBinding:
    channel: str
    destination: str
    broker: str  # kafka | rabbitmq | unknown
    kind: str  # topic | queue | address | channel


def load_messaging_config(repo_root: Path) -> dict[str, ChannelBinding]:
    return _bindings_from_values(load_application_properties(repo_root))


def load_application_properties(repo_root: Path) -> dict[str, str]:
    """Load flattened Spring / MicroProfile keys from application config files."""
    values: dict[str, str] = {}
    for directory in CONFIG_DIRS:
        for name in CONFIG_NAMES:
            path = repo_root / directory / name
            if path.is_file():
                values.update(_read_config_file(path))
    return _resolve_property_refs(values)


def _resolve_property_refs(values: dict[str, str]) -> dict[str, str]:
    resolved = dict(values)
    for _ in range(4):
        changed = False
        for key, value in list(resolved.items()):
            next_value = resolve_placeholders(value, resolved, keep_unresolved=True)
            if next_value != value:
                resolved[key] = next_value
                changed = True
        if not changed:
            break
    return resolved


_PLACEHOLDER = re.compile(r"\$\{([^}:]+)(?::([^}]*))?\}")


def resolve_placeholders(
    value: str,
    properties: dict[str, str],
    *,
    keep_unresolved: bool = True,
) -> str:
    """Replace ``${key}`` / ``${key:default}`` from application properties."""

    def replace(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        default = match.group(2)
        if key in properties:
            return properties[key]
        if default is not None:
            return default
        return match.group(0) if keep_unresolved else ""

    return _PLACEHOLDER.sub(replace, value)


def resolve_channel(
    channel: str,
    config: dict[str, ChannelBinding],
) -> ChannelBinding:
    if channel in config:
        return config[channel]
    return ChannelBinding(channel=channel, destination=channel, broker="kafka", kind="channel")


def _read_config_file(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in {".yml", ".yaml"}:
        return _flatten_yaml(text)
    return _parse_properties(text)


def _parse_properties(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        if "=" in line:
            key, value = line.split("=", 1)
        elif ":" in line:
            key, value = line.split(":", 1)
        else:
            continue
        cleaned = key.strip()
        if cleaned.startswith("%"):
            continue
        values[cleaned] = value.strip().strip("'\"")
    return values


def _flatten_yaml(text: str) -> dict[str, str]:
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return {}
    flat: dict[str, str] = {}
    _flatten(data, "", flat)
    return flat


def _flatten(value: Any, prefix: str, out: dict[str, str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            if key_text.startswith("%"):
                continue
            next_prefix = f"{prefix}.{key_text}" if prefix else key_text
            _flatten(child, next_prefix, out)
        return
    if prefix:
        out[prefix] = "" if value is None else str(value)


def _bindings_from_values(values: dict[str, str]) -> dict[str, ChannelBinding]:
    channels: dict[str, dict[str, str]] = {}
    for key, value in values.items():
        parts = key.split(".")
        # mp.messaging.incoming.<channel>.topic
        if len(parts) >= 5 and parts[0] == "mp" and parts[1] == "messaging":
            direction, channel, attr = parts[2], parts[3], parts[4]
            if direction not in {"incoming", "outgoing"}:
                continue
            channels.setdefault(channel, {})[attr] = value
    bindings: dict[str, ChannelBinding] = {}
    for channel, attrs in channels.items():
        destination = attrs.get("topic") or attrs.get("queue") or attrs.get("address") or channel
        connector = (attrs.get("connector") or "").lower()
        if attrs.get("topic") or "kafka" in connector:
            broker, kind = "kafka", "topic" if attrs.get("topic") else "channel"
        elif (
            attrs.get("queue")
            or attrs.get("address")
            or "rabbit" in connector
            or "amqp" in connector
        ):
            broker, kind = (
                "rabbitmq",
                "queue" if attrs.get("queue") or attrs.get("address") else "channel",
            )
        else:
            broker, kind = "kafka", "channel"
        bindings[channel] = ChannelBinding(
            channel=channel,
            destination=destination,
            broker=broker,
            kind=kind,
        )
    return bindings
