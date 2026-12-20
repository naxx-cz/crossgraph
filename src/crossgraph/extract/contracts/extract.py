"""Dispatch SOAP, WSDL, XSD, Avro, and JSON Schema extractors."""

from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.contracts.schemas import (
    extract_avro,
    extract_json_schema,
    extract_schema_code,
    is_avro_file,
    is_json_schema_file,
)
from crossgraph.extract.contracts.soap import (
    extract_soap_code,
    extract_wsdl,
    extract_xsd,
    is_wsdl_file,
    is_xsd_file,
)


def is_contract_file(path: Path, relative_path: str = "", source: str = "") -> bool:
    return bool(
        is_wsdl_file(path, source, relative_path)
        or is_xsd_file(path, source, relative_path)
        or is_avro_file(path)
        or is_json_schema_file(path, source)
        or path.name.lower().endswith(".schema.json")
    )


def extract_contracts(ctx: FileContext) -> Extraction:
    result = Extraction()
    if is_wsdl_file(ctx.path, ctx.source, ctx.relative_path):
        result.extend(extract_wsdl(ctx))
        return result
    if is_xsd_file(ctx.path, ctx.source, ctx.relative_path):
        result.extend(extract_xsd(ctx))
        return result
    if is_avro_file(ctx.path):
        result.extend(extract_avro(ctx))
        return result
    if is_json_schema_file(ctx.path, ctx.source):
        result.extend(extract_json_schema(ctx))
        return result
    result.extend(extract_soap_code(ctx))
    result.extend(extract_schema_code(ctx))
    return result
