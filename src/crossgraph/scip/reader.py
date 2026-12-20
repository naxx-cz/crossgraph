"""Lightweight SCIP protobuf reader and symbol-string parser.

Decodes the official ``scip.proto`` wire format without a generated stub or
the ``protobuf`` package. Field numbers follow Sourcegraph SCIP:

* Index, Metadata, ToolInfo, Document, Occurrence
* SymbolInformation, Relationship
"""

from __future__ import annotations

import gzip
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Occurrence.symbol_roles bitset (scip.SymbolRole).
SYMBOL_ROLE_DEFINITION = 0x1
SYMBOL_ROLE_IMPORT = 0x2
SYMBOL_ROLE_WRITE_ACCESS = 0x4
SYMBOL_ROLE_READ_ACCESS = 0x8
SYMBOL_ROLE_GENERATED = 0x10
SYMBOL_ROLE_TEST = 0x20
SYMBOL_ROLE_FORWARD_DEFINITION = 0x40

ROLE_NAMES = {
    SYMBOL_ROLE_DEFINITION: "definition",
    SYMBOL_ROLE_IMPORT: "import",
    SYMBOL_ROLE_WRITE_ACCESS: "write",
    SYMBOL_ROLE_READ_ACCESS: "read",
    SYMBOL_ROLE_GENERATED: "generated",
    SYMBOL_ROLE_TEST: "test",
    SYMBOL_ROLE_FORWARD_DEFINITION: "forward_definition",
}

# SymbolInformation.Kind values used for display / symbol_kind.
SCIP_KIND_NAMES = {
    7: "class",
    9: "constructor",
    11: "enum",
    15: "field",
    17: "function",
    21: "interface",
    26: "method",
    29: "module",
    30: "namespace",
    35: "package",
    41: "property",
    42: "protocol",
    49: "struct",
    53: "trait",
    54: "type",
    55: "type_alias",
    56: "type_class",
    66: "abstract_method",
    80: "static_method",
}


class ScipDecodeError(ValueError):
    """Raised when a SCIP payload cannot be decoded."""


@dataclass(slots=True)
class ParsedSymbol:
    raw: str
    scheme: str = ""
    manager: str = ""
    package: str = ""
    version: str = ""
    descriptor: str = ""
    canonical_symbol: str = ""
    local: bool = False
    local_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw,
            "scheme": self.scheme,
            "manager": self.manager,
            "package": self.package,
            "version": self.version,
            "descriptor": self.descriptor,
            "canonical_symbol": self.canonical_symbol,
            "local": self.local,
            "local_id": self.local_id,
        }


@dataclass(slots=True)
class ScipRange:
    start_line: int
    start_character: int
    end_line: int
    end_character: int

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.start_line, self.start_character, self.end_line, self.end_character)


@dataclass(slots=True)
class ScipRelationship:
    symbol: str
    is_reference: bool = False
    is_implementation: bool = False
    is_type_definition: bool = False
    is_definition: bool = False


@dataclass(slots=True)
class ScipOccurrence:
    symbol: str
    symbol_roles: int = 0
    range: ScipRange | None = None
    override_documentation: list[str] = field(default_factory=list)

    @property
    def is_definition(self) -> bool:
        return bool(self.symbol_roles & (SYMBOL_ROLE_DEFINITION | SYMBOL_ROLE_FORWARD_DEFINITION))

    def role_names(self) -> list[str]:
        return [name for bit, name in ROLE_NAMES.items() if self.symbol_roles & bit]


@dataclass(slots=True)
class ScipSymbolInformation:
    symbol: str
    documentation: list[str] = field(default_factory=list)
    relationships: list[ScipRelationship] = field(default_factory=list)
    kind: int = 0
    display_name: str = ""
    enclosing_symbol: str = ""


@dataclass(slots=True)
class ScipDocument:
    relative_path: str
    language: str = ""
    occurrences: list[ScipOccurrence] = field(default_factory=list)
    symbols: list[ScipSymbolInformation] = field(default_factory=list)


@dataclass(slots=True)
class ScipMetadata:
    project_root: str = ""
    tool_name: str = ""
    tool_version: str = ""
    tool_arguments: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ScipIndex:
    metadata: ScipMetadata = field(default_factory=ScipMetadata)
    documents: list[ScipDocument] = field(default_factory=list)
    external_symbols: list[ScipSymbolInformation] = field(default_factory=list)


def parse_scip_file(path: Path | str) -> ScipIndex:
    payload = Path(path).read_bytes()
    return parse_scip_bytes(payload)


def parse_scip_bytes(payload: bytes) -> ScipIndex:
    if payload.startswith(b"\x1f\x8b"):
        payload = gzip.decompress(payload)
    if not payload:
        raise ScipDecodeError("SCIP index is empty")
    index = ScipIndex()
    for field_no, wire, value in _iter_fields(payload):
        if field_no == 1 and wire == 2:
            index.metadata = _parse_metadata(value)
        elif field_no == 2 and wire == 2:
            index.documents.append(_parse_document(value))
        elif field_no == 3 and wire == 2:
            index.external_symbols.append(_parse_symbol_information(value))
    return index


def parse_symbol(symbol: str, *, repo: str | None = None, path: str | None = None) -> ParsedSymbol:
    """Parse a SCIP symbol string into structured components.

    Global symbols use ``<scheme> <manager> <package> <version> <descriptor>``.
    Spaces inside a component are escaped as a double space. The canonical
    form drops ``version`` so definitions and references match across patch
    or minor bumps.
    """
    raw = (symbol or "").strip()
    parsed = ParsedSymbol(raw=raw)
    if not raw:
        parsed.canonical_symbol = ""
        return parsed
    if raw.startswith("local "):
        local_id = raw[6:]
        parsed.local = True
        parsed.local_id = local_id
        scope = ":".join(part for part in (repo or "", path or "") if part)
        parsed.canonical_symbol = f"local {scope} {local_id}".strip()
        parsed.descriptor = local_id
        return parsed
    tokens = _split_symbol_tokens(raw)
    if len(tokens) < 5:
        parsed.descriptor = raw
        parsed.canonical_symbol = raw
        return parsed
    parsed.scheme = tokens[0]
    parsed.manager = tokens[1]
    parsed.package = tokens[2]
    parsed.version = tokens[3]
    parsed.descriptor = " ".join(tokens[4:])
    parsed.canonical_symbol = " ".join(
        [parsed.scheme, parsed.manager, parsed.package, parsed.descriptor]
    )
    return parsed


def display_name_for(parsed: ParsedSymbol, fallback: str = "") -> str:
    if fallback:
        return fallback
    descriptor = parsed.descriptor or parsed.local_id or parsed.raw
    if not descriptor:
        return parsed.raw or "symbol"
    trimmed = descriptor.rstrip("#./:!")
    for separator in ("/", "#", ".", ":"):
        if separator in trimmed:
            trimmed = trimmed.rsplit(separator, 1)[-1]
    trimmed = trimmed.split("(", 1)[0].strip("`")
    return trimmed or descriptor


def kind_name(kind: int) -> str | None:
    if not kind:
        return None
    return SCIP_KIND_NAMES.get(kind, f"kind_{kind}")


def _split_symbol_tokens(symbol: str) -> list[str]:
    tokens: list[str] = []
    current: list[str] = []
    index = 0
    length = len(symbol)
    while index < length:
        char = symbol[index]
        if char == " ":
            if index + 1 < length and symbol[index + 1] == " ":
                current.append(" ")
                index += 2
                continue
            tokens.append("".join(current))
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    tokens.append("".join(current))
    return tokens


def _parse_metadata(payload: bytes) -> ScipMetadata:
    metadata = ScipMetadata()
    for field_no, wire, value in _iter_fields(payload):
        if field_no == 2 and wire == 2:
            tool = _parse_tool_info(value)
            metadata.tool_name = tool[0]
            metadata.tool_version = tool[1]
            metadata.tool_arguments = tool[2]
        elif field_no == 3 and wire == 2:
            metadata.project_root = _as_str(value)
    return metadata


def _parse_tool_info(payload: bytes) -> tuple[str, str, list[str]]:
    name = ""
    version = ""
    arguments: list[str] = []
    for field_no, wire, value in _iter_fields(payload):
        if field_no == 1 and wire == 2:
            name = _as_str(value)
        elif field_no == 2 and wire == 2:
            version = _as_str(value)
        elif field_no == 3 and wire == 2:
            arguments.append(_as_str(value))
    return name, version, arguments


def _parse_document(payload: bytes) -> ScipDocument:
    document = ScipDocument(relative_path="")
    for field_no, wire, value in _iter_fields(payload):
        if field_no == 1 and wire == 2:
            document.relative_path = _as_str(value)
        elif field_no == 2 and wire == 2:
            document.occurrences.append(_parse_occurrence(value))
        elif field_no == 3 and wire == 2:
            document.symbols.append(_parse_symbol_information(value))
        elif field_no == 4 and wire == 2:
            document.language = _as_str(value)
    return document


def _parse_occurrence(payload: bytes) -> ScipOccurrence:
    occurrence = ScipOccurrence(symbol="")
    packed_range: list[int] = []
    typed_range: ScipRange | None = None
    for field_no, wire, value in _iter_fields(payload):
        if field_no == 1:
            packed_range.extend(_as_int32s(wire, value))
        elif field_no == 2 and wire == 2:
            occurrence.symbol = _as_str(value)
        elif field_no == 3 and wire == 0:
            occurrence.symbol_roles = int(value)
        elif field_no == 4 and wire == 2:
            occurrence.override_documentation.append(_as_str(value))
        elif field_no == 8 and wire == 2:
            typed_range = _parse_single_line_range(value)
        elif field_no == 9 and wire == 2:
            typed_range = _parse_multi_line_range(value)
    occurrence.range = typed_range or _range_from_ints(packed_range)
    return occurrence


def _parse_symbol_information(payload: bytes) -> ScipSymbolInformation:
    info = ScipSymbolInformation(symbol="")
    for field_no, wire, value in _iter_fields(payload):
        if field_no == 1 and wire == 2:
            info.symbol = _as_str(value)
        elif field_no == 3 and wire == 2:
            info.documentation.append(_as_str(value))
        elif field_no == 4 and wire == 2:
            info.relationships.append(_parse_relationship(value))
        elif field_no == 5 and wire == 0:
            info.kind = int(value)
        elif field_no == 6 and wire == 2:
            info.display_name = _as_str(value)
        elif field_no == 8 and wire == 2:
            info.enclosing_symbol = _as_str(value)
    return info


def _parse_relationship(payload: bytes) -> ScipRelationship:
    relationship = ScipRelationship(symbol="")
    for field_no, wire, value in _iter_fields(payload):
        if field_no == 1 and wire == 2:
            relationship.symbol = _as_str(value)
        elif field_no == 2 and wire == 0:
            relationship.is_reference = bool(value)
        elif field_no == 3 and wire == 0:
            relationship.is_implementation = bool(value)
        elif field_no == 4 and wire == 0:
            relationship.is_type_definition = bool(value)
        elif field_no == 5 and wire == 0:
            relationship.is_definition = bool(value)
    return relationship


def _parse_single_line_range(payload: bytes) -> ScipRange:
    line = 0
    start = 0
    end = 0
    for field_no, wire, value in _iter_fields(payload):
        if wire != 0:
            continue
        if field_no == 1:
            line = int(value)
        elif field_no == 2:
            start = int(value)
        elif field_no == 3:
            end = int(value)
    return ScipRange(line, start, line, end)


def _parse_multi_line_range(payload: bytes) -> ScipRange:
    start_line = 0
    start_character = 0
    end_line = 0
    end_character = 0
    for field_no, wire, value in _iter_fields(payload):
        if wire != 0:
            continue
        if field_no == 1:
            start_line = int(value)
        elif field_no == 2:
            start_character = int(value)
        elif field_no == 3:
            end_line = int(value)
        elif field_no == 4:
            end_character = int(value)
    return ScipRange(start_line, start_character, end_line, end_character)


def _range_from_ints(values: list[int]) -> ScipRange | None:
    if len(values) == 3:
        return ScipRange(values[0], values[1], values[0], values[2])
    if len(values) >= 4:
        return ScipRange(values[0], values[1], values[2], values[3])
    return None


def _iter_fields(payload: bytes) -> list[tuple[int, int, Any]]:
    fields: list[tuple[int, int, Any]] = []
    offset = 0
    length = len(payload)
    while offset < length:
        key, offset = _read_varint(payload, offset)
        field_no = key >> 3
        wire = key & 0x07
        if field_no == 0:
            raise ScipDecodeError("Invalid protobuf field number 0")
        if wire == 0:
            value, offset = _read_varint(payload, offset)
            fields.append((field_no, wire, value))
        elif wire == 1:
            if offset + 8 > length:
                raise ScipDecodeError("Truncated 64-bit protobuf field")
            fields.append((field_no, wire, payload[offset : offset + 8]))
            offset += 8
        elif wire == 2:
            size, offset = _read_varint(payload, offset)
            end = offset + size
            if end > length:
                raise ScipDecodeError("Truncated length-delimited protobuf field")
            fields.append((field_no, wire, payload[offset:end]))
            offset = end
        elif wire == 5:
            if offset + 4 > length:
                raise ScipDecodeError("Truncated 32-bit protobuf field")
            fields.append((field_no, wire, payload[offset : offset + 4]))
            offset += 4
        else:
            raise ScipDecodeError(f"Unsupported protobuf wire type {wire}")
    return fields


def _read_varint(payload: bytes, offset: int) -> tuple[int, int]:
    result = 0
    shift = 0
    length = len(payload)
    while offset < length:
        byte = payload[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, offset
        shift += 7
        if shift > 63:
            raise ScipDecodeError("Protobuf varint is too long")
    raise ScipDecodeError("Truncated protobuf varint")


def _as_str(value: bytes) -> str:
    return value.decode("utf-8", errors="replace")


def _as_int32s(wire: int, value: Any) -> list[int]:
    if wire == 0:
        return [int(value)]
    if wire != 2:
        return []
    numbers: list[int] = []
    offset = 0
    payload = value
    while offset < len(payload):
        number, offset = _read_varint(payload, offset)
        numbers.append(_as_signed_int32(number))
    return numbers


def _as_signed_int32(value: int) -> int:
    value &= 0xFFFFFFFF
    if value >= 0x80000000:
        return value - 0x100000000
    return value
