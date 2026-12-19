"""Load MicroProfile / SmallRye messaging channel mappings from repo config."""

from __future__ import annotations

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
    values: dict[str, str] = {}
    for directory in CONFIG_DIRS:
        for name in CONFIG_NAMES:
            path = repo_root / directory / name
            if path.is_file():
                values.update(_read_config_file(path))
    return _bindings_from_values(values)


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
        values[key.strip()] = value.strip().strip("'\"")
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
            next_prefix = f"{prefix}.{key}" if prefix else str(key)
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
        destination = (
            attrs.get("topic")
            or attrs.get("queue")
            or attrs.get("address")
            or channel
        )
        connector = (attrs.get("connector") or "").lower()
        if attrs.get("topic") or "kafka" in connector:
            broker, kind = "kafka", "topic" if attrs.get("topic") else "channel"
        elif attrs.get("queue") or attrs.get("address") or "rabbit" in connector:
            broker, kind = "rabbitmq", "queue" if attrs.get("queue") or attrs.get("address") else "channel"
        else:
            broker, kind = "kafka", "channel"
        bindings[channel] = ChannelBinding(
            channel=channel,
            destination=destination,
            broker=broker,
            kind=kind,
        )
    return bindings
