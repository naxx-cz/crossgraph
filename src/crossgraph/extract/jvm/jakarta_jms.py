"""Jakarta / Java EE JMS extraction for MDBs and JMSContext producers."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import line_of
from crossgraph.extract.jvm.config import load_application_properties, resolve_placeholders
from crossgraph.extract.messaging.emit import add_jms
from crossgraph.ids import file_id

MESSAGE_DRIVEN = "@MessageDriven"
ACTIVATION = re.compile(
    r"""@ActivationConfigProperty\s*\(\s*(?P<args>[\s\S]*?)\)""",
)
PROPERTY_NAME = re.compile(r"""propertyName\s*=\s*[\"'](?P<name>[^\"']+)[\"']""")
PROPERTY_VALUE = re.compile(r"""propertyValue\s*=\s*[\"'](?P<value>[^\"']+)[\"']""")
RESOURCE_FIELD = re.compile(
    r"""@Resource\s*(?:\(\s*(?P<args>[^)]*)\))?\s+(?:[\w.<>,\[\]?]+\s+)+(?P<field>[A-Za-z_][\w]*)\s*;""",
)
RESOURCE_LOOKUP = re.compile(r"""(?:lookup|mappedName|name)\s*=\s*[\"'](?P<value>[^\"']+)[\"']""")
JMS_SEND = re.compile(
    r"""(?:createProducer\s*\(\s*\)\s*\.\s*)?send\s*\(\s*(?P<dest>[^,)]+)""",
)
STRING_LIT = re.compile(r"""^[\"'](?P<value>[^\"']+)[\"']$""")
JNDI_PREFIX = re.compile(r"^(?:java:|jms/)", re.IGNORECASE)


def extract_jakarta_jms(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_jms(source):
        return
    if "JmsTemplate" in source and "JMSContext" not in source and MESSAGE_DRIVEN not in source:
        return
    owner = file_id(ctx.repo, ctx.relative_path)
    properties = load_application_properties(ctx.repo_root)
    destinations = _resource_destinations(source, properties)
    if MESSAGE_DRIVEN in source:
        block = _annotation_block(source, "MessageDriven")
        line = source.find(MESSAGE_DRIVEN)
        for destination in _activation_destinations(block, properties):
            add_jms(
                result,
                owner,
                destination,
                "consume",
                line_of(source, max(line, 0)),
                extra={"framework": "jakarta-jms"},
            )
    if "jms" not in source.lower() and "JMS" not in source and "Queue" not in source:
        return
    for match in JMS_SEND.finditer(source):
        raw = match.group("dest").strip()
        destination = _resolve_destination(raw, destinations, properties)
        if destination:
            add_jms(
                result,
                owner,
                destination,
                "produce",
                line_of(source, match.start()),
                extra={"framework": "jakarta-jms"},
            )


def _looks_like_jms(source: str) -> bool:
    return any(
        token in source
        for token in (
            "@MessageDriven",
            "jakarta.jms",
            "javax.jms",
            "JMSContext",
            "MessageListener",
        )
    )


def _activation_destinations(block: str, properties: dict[str, str]) -> list[str]:
    found: list[str] = []
    for match in ACTIVATION.finditer(block):
        args = match.group("args")
        name_match = PROPERTY_NAME.search(args)
        value_match = PROPERTY_VALUE.search(args)
        if not name_match or not value_match:
            continue
        if name_match.group("name") not in {"destination", "destinationLookup"}:
            continue
        resolved = _canonical_destination(
            resolve_placeholders(value_match.group("value"), properties)
        )
        if resolved and resolved not in found:
            found.append(resolved)
    return found


def _resource_destinations(source: str, properties: dict[str, str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for match in RESOURCE_FIELD.finditer(source):
        args = match.group("args") or ""
        lookup = RESOURCE_LOOKUP.search(args)
        if not lookup:
            continue
        mapping[match.group("field")] = _canonical_destination(
            resolve_placeholders(lookup.group("value"), properties)
        )
    return mapping


def _resolve_destination(raw: str, destinations: dict[str, str], properties: dict[str, str]) -> str:
    literal = STRING_LIT.match(raw)
    if literal:
        return _canonical_destination(resolve_placeholders(literal.group("value"), properties))
    name = raw.split(".")[-1].strip()
    return destinations.get(name, "")


def _canonical_destination(value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    if "/" in text and (JNDI_PREFIX.search(text) or text.startswith("/")):
        return text.rstrip("/").rsplit("/", 1)[-1]
    return text


def _annotation_block(source: str, name: str) -> str:
    index = source.find(f"@{name}")
    if index < 0:
        return ""
    cursor = index + len(name) + 1
    while cursor < len(source) and source[cursor].isspace():
        cursor += 1
    if cursor >= len(source) or source[cursor] != "(":
        return ""
    depth = 0
    for end in range(cursor, len(source)):
        if source[end] == "(":
            depth += 1
        elif source[end] == ")":
            depth -= 1
            if depth == 0:
                return source[cursor + 1 : end]
    return source[cursor + 1 :]
