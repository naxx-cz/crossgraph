"""Minimal SCIP protobuf encoder used to build binary test fixtures."""

from __future__ import annotations

from typing import Any


def encode_index(
    *,
    documents: list[dict[str, Any]],
    tool_name: str = "scip-fixture",
    tool_version: str = "0.0.1",
    project_root: str = "file:///workspace",
    external_symbols: list[dict[str, Any]] | None = None,
) -> bytes:
    payload = _message_field(1, _encode_metadata(tool_name, tool_version, project_root))
    for document in documents:
        payload += _message_field(2, _encode_document(document))
    for info in external_symbols or []:
        payload += _message_field(3, _encode_symbol_information(info))
    return payload


def _encode_metadata(tool_name: str, tool_version: str, project_root: str) -> bytes:
    tool = _string_field(1, tool_name) + _string_field(2, tool_version)
    return _message_field(2, tool) + _string_field(3, project_root)


def _encode_document(document: dict[str, Any]) -> bytes:
    payload = _string_field(1, str(document["relative_path"]))
    if document.get("language"):
        payload += _string_field(4, str(document["language"]))
    for occurrence in document.get("occurrences") or []:
        payload += _message_field(2, _encode_occurrence(occurrence))
    for info in document.get("symbols") or []:
        payload += _message_field(3, _encode_symbol_information(info))
    return payload


def _encode_occurrence(occurrence: dict[str, Any]) -> bytes:
    payload = b""
    rng = occurrence.get("range")
    if rng:
        packed = b"".join(_varint(int(value)) for value in rng)
        payload += _bytes_field(1, packed)
    payload += _string_field(2, str(occurrence["symbol"]))
    payload += _varint_field(3, int(occurrence.get("roles") or 0))
    return payload


def _encode_symbol_information(info: dict[str, Any]) -> bytes:
    payload = _string_field(1, str(info["symbol"]))
    for doc in info.get("documentation") or []:
        payload += _string_field(3, str(doc))
    for relationship in info.get("relationships") or []:
        payload += _message_field(4, _encode_relationship(relationship))
    if info.get("kind"):
        payload += _varint_field(5, int(info["kind"]))
    if info.get("display_name"):
        payload += _string_field(6, str(info["display_name"]))
    return payload


def _encode_relationship(relationship: dict[str, Any]) -> bytes:
    payload = _string_field(1, str(relationship["symbol"]))
    if relationship.get("is_reference"):
        payload += _varint_field(2, 1)
    if relationship.get("is_implementation"):
        payload += _varint_field(3, 1)
    if relationship.get("is_type_definition"):
        payload += _varint_field(4, 1)
    if relationship.get("is_definition"):
        payload += _varint_field(5, 1)
    return payload


def _varint(value: int) -> bytes:
    out = bytearray()
    remaining = value
    while remaining > 0x7F:
        out.append((remaining & 0x7F) | 0x80)
        remaining >>= 7
    out.append(remaining & 0x7F)
    return bytes(out)


def _key(field: int, wire: int) -> bytes:
    return _varint((field << 3) | wire)


def _varint_field(field: int, value: int) -> bytes:
    return _key(field, 0) + _varint(value)


def _bytes_field(field: int, payload: bytes) -> bytes:
    return _key(field, 2) + _varint(len(payload)) + payload


def _string_field(field: int, value: str) -> bytes:
    return _bytes_field(field, value.encode("utf-8"))


def _message_field(field: int, payload: bytes) -> bytes:
    return _bytes_field(field, payload)
