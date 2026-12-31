""".NET csproj and Directory.Packages.props NuGet extraction."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies.coords import nuget_coordinate
from crossgraph.extract.dependencies.emit import depend_on_artifact, provide_artifact
from crossgraph.extract.xmlsafe import XML_PARSE_ERRORS, parse_xml


def is_nuget_file(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith(".csproj") or name == "directory.packages.props"


def extract_nuget(ctx: FileContext) -> Extraction:
    result = Extraction()
    try:
        root = parse_xml(ctx.source)
    except XML_PARSE_ERRORS:
        return result
    if ctx.path.name.lower() == "directory.packages.props":
        return _extract_central_packages(ctx, root)
    return _extract_csproj(ctx, root)


def _extract_csproj(ctx: FileContext, root: ET.Element) -> Extraction:
    result = Extraction()
    package_id = _property(root, "PackageId") or _property(root, "AssemblyName") or ctx.path.stem
    version = _property(root, "Version") or _property(root, "PackageVersion") or _property(root, "VersionPrefix")
    packaging = _property(root, "PackageType") or "nuget"
    if package_id:
        provide_artifact(
            result,
            ctx,
            nuget_coordinate(package_id),
            ecosystem="nuget",
            name=package_id,
            version=version or None,
            packaging=packaging,
        )
    for node in root.iter():
        tag = _local(node.tag)
        if tag == "PackageReference":
            include = (node.attrib.get("Include") or node.attrib.get("Update") or "").strip()
            version = (
                node.attrib.get("Version")
                or node.attrib.get("VersionOverride")
                or _child_text(node, "Version")
                or _child_text(node, "VersionOverride")
            )
            if include:
                depend_on_artifact(
                    result,
                    ctx,
                    nuget_coordinate(include),
                    ecosystem="nuget",
                    name=include,
                    version=version or None,
                    scope="package",
                )
        elif tag == "ProjectReference":
            include = (node.attrib.get("Include") or "").strip()
            referenced = _resolve_project_reference(ctx, include)
            if referenced:
                depend_on_artifact(
                    result,
                    ctx,
                    nuget_coordinate(referenced),
                    ecosystem="nuget",
                    name=referenced,
                    scope="project",
                    extra={"project_reference": include},
                )
    return result


def _extract_central_packages(ctx: FileContext, root: ET.Element) -> Extraction:
    result = Extraction()
    for node in root.iter():
        if _local(node.tag) != "PackageVersion":
            continue
        include = (node.attrib.get("Include") or node.attrib.get("Update") or "").strip()
        version = node.attrib.get("Version") or _child_text(node, "Version")
        if include:
            depend_on_artifact(
                result,
                ctx,
                nuget_coordinate(include),
                ecosystem="nuget",
                name=include,
                version=version or None,
                scope="central",
            )
    return result


def _resolve_project_reference(ctx: FileContext, include: str) -> str:
    if not include:
        return ""
    relative = include.replace("\\", "/")
    candidate = (ctx.path.parent / relative).resolve()
    stem = Path(relative).stem
    if candidate.is_file():
        try:
            root = parse_xml(candidate.read_text(encoding="utf-8"))
        except (OSError, *XML_PARSE_ERRORS):
            return stem
        return _property(root, "PackageId") or _property(root, "AssemblyName") or candidate.stem
    return stem


def _property(root: ET.Element, name: str) -> str:
    for node in root.iter():
        if _local(node.tag) == name and node.text:
            return node.text.strip()
    return ""


def _child_text(node: ET.Element, name: str) -> str:
    for child in list(node):
        if _local(child.tag) == name and child.text:
            return child.text.strip()
    return ""


def _local(tag: str) -> str:
    if tag.startswith("{"):
        return tag.rsplit("}", 1)[-1]
    return tag
