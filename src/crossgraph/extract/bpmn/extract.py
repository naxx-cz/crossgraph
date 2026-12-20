"""Dispatch BPMN / DMN XML parsers and code-side workflow extractors."""

from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.bpmn.code import extract_bpmn_code
from crossgraph.extract.bpmn.xmlparse import extract_bpmn_xml, extract_dmn_xml


def extract_bpmn(ctx: FileContext) -> Extraction:
    result = Extraction()
    if is_bpmn_file(ctx.path, ctx.source, ctx.relative_path):
        result.extend(extract_bpmn_xml(ctx))
        return result
    if is_dmn_file(ctx.path, ctx.source, ctx.relative_path):
        result.extend(extract_dmn_xml(ctx))
        return result
    result.extend(extract_bpmn_code(ctx))
    return result


def is_bpmn_file(path: Path, source: str = "", relative_path: str = "") -> bool:
    name = path.name.lower()
    relative = relative_path.lower()
    if name.endswith((".bpmn", ".bpmn20.xml", ".bpmn2")):
        return True
    if path.suffix.lower() != ".xml":
        return False
    head = source[:1500].lower()
    if "databasechangelog" in head or "liquibase" in head:
        return False
    if "bpmn" in head and ("<process" in head or ":process" in head or "definitions" in head):
        return True
    return "/bpmn/" in relative or name.endswith(".bpmn.xml")


def is_dmn_file(path: Path, source: str = "", relative_path: str = "") -> bool:
    name = path.name.lower()
    relative = relative_path.lower()
    if name.endswith((".dmn", ".dmn11.xml")):
        return True
    if path.suffix.lower() != ".xml":
        return False
    head = source[:1500].lower()
    if "databasechangelog" in head:
        return False
    if "dmn" in head and ("<decision" in head or ":decision" in head):
        return True
    return "/dmn/" in relative
