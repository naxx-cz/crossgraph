"""Maven pom.xml artifact and dependency extraction."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies.coords import maven_coordinate
from crossgraph.extract.dependencies.emit import depend_on_artifact, import_bom, provide_artifact
from crossgraph.extract.xmlsafe import XML_PARSE_ERRORS, parse_xml

PROPERTY_REF = re.compile(r"\$\{([^}]+)\}")
MAVEN_NS = "http://maven.apache.org/POM/4.0.0"


def extract_maven(ctx: FileContext) -> Extraction:
    result = Extraction()
    try:
        root = parse_xml(ctx.source)
    except XML_PARSE_ERRORS:
        return result
    if _local(root.tag) != "project":
        return result

    parent = _child(root, "parent")
    parent_group = _text(_child(parent, "groupId")) if parent is not None else ""
    parent_artifact = _text(_child(parent, "artifactId")) if parent is not None else ""
    parent_version = _text(_child(parent, "version")) if parent is not None else ""

    group_id = _text(_child(root, "groupId")) or parent_group
    artifact_id = _text(_child(root, "artifactId"))
    version = _text(_child(root, "version")) or parent_version
    packaging = _text(_child(root, "packaging")) or "jar"

    properties = _properties(root)
    if group_id:
        properties.setdefault("project.groupId", group_id)
        properties.setdefault("pom.groupId", group_id)
        properties.setdefault("groupId", group_id)
    if artifact_id:
        properties.setdefault("project.artifactId", artifact_id)
        properties.setdefault("pom.artifactId", artifact_id)
    if version:
        properties.setdefault("project.version", version)
        properties.setdefault("pom.version", version)
        properties.setdefault("version", version)
    if parent_group:
        properties.setdefault("project.parent.groupId", parent_group)
    if parent_artifact:
        properties.setdefault("project.parent.artifactId", parent_artifact)
    if parent_version:
        properties.setdefault("project.parent.version", parent_version)
        properties.setdefault("parent.version", parent_version)

    group_id = _interpolate(group_id, properties)
    artifact_id = _interpolate(artifact_id, properties)
    version = _interpolate(version, properties)
    packaging = _interpolate(packaging, properties) or "jar"
    parent_group = _interpolate(parent_group, properties)
    parent_artifact = _interpolate(parent_artifact, properties)
    parent_version = _interpolate(parent_version, properties)

    modules = [
        _interpolate(_text(module), properties)
        for module in _children(_child(root, "modules"), "module")
        if _text(module)
    ]
    managed = _child(root, "dependencyManagement")
    managed_deps = _dependencies(_child(managed, "dependencies") if managed is not None else None)
    is_bom = packaging == "pom" and (
        "bom" in (artifact_id or "").lower() or bool(managed_deps)
    )

    if group_id and artifact_id:
        extra = {"group_id": group_id, "artifact_id": artifact_id}
        if modules:
            extra["modules"] = modules
        provide_artifact(
            result,
            ctx,
            maven_coordinate(group_id, artifact_id),
            ecosystem="maven",
            name=artifact_id,
            version=version or None,
            packaging=packaging,
            is_bom=is_bom,
            extra=extra,
        )

    if parent_group and parent_artifact:
        depend_on_artifact(
            result,
            ctx,
            maven_coordinate(parent_group, parent_artifact),
            ecosystem="maven",
            name=parent_artifact,
            version=parent_version or None,
            scope="parent",
            extra={"group_id": parent_group, "artifact_id": parent_artifact, "parent": True},
        )

    for dep in managed_deps:
        _emit_dependency(result, ctx, dep, properties, managed=True)
    for dep in _dependencies(_child(root, "dependencies")):
        _emit_dependency(result, ctx, dep, properties, managed=False)
    return result


def _emit_dependency(
    result: Extraction,
    ctx: FileContext,
    dep: ET.Element,
    properties: dict[str, str],
    *,
    managed: bool,
) -> None:
    group_id = _interpolate(_text(_child(dep, "groupId")), properties)
    artifact_id = _interpolate(_text(_child(dep, "artifactId")), properties)
    version = _interpolate(_text(_child(dep, "version")), properties)
    scope = _interpolate(_text(_child(dep, "scope")), properties) or ("import" if managed else "compile")
    dep_type = _interpolate(_text(_child(dep, "type")), properties) or "jar"
    optional = _interpolate(_text(_child(dep, "optional")), properties).lower() == "true"
    if not group_id or not artifact_id:
        return
    coordinate = maven_coordinate(group_id, artifact_id)
    extra = {
        "group_id": group_id,
        "artifact_id": artifact_id,
        "type": dep_type,
        "optional": optional,
        "managed": managed,
    }
    if scope == "import" and (dep_type == "pom" or managed):
        import_bom(
            result,
            ctx,
            coordinate,
            ecosystem="maven",
            name=artifact_id,
            version=version or None,
            scope="import",
            extra=extra,
        )
        return
    if managed:
        # Version alignment only; consumers still declare the actual dependency.
        return
    depend_on_artifact(
        result,
        ctx,
        coordinate,
        ecosystem="maven",
        name=artifact_id,
        version=version or None,
        scope=scope,
        extra=extra,
    )


def _properties(root: ET.Element) -> dict[str, str]:
    props: dict[str, str] = {}
    node = _child(root, "properties")
    if node is None:
        return props
    for child in list(node):
        key = _local(child.tag)
        value = _text(child)
        if key:
            props[key] = value
    return props


def _interpolate(value: str, properties: dict[str, str], *, depth: int = 0) -> str:
    if not value or "${" not in value or depth > 8:
        return value
    resolved = dict(properties)

    def replace(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        if key in resolved:
            return resolved[key]
        return match.group(0)

    updated = PROPERTY_REF.sub(replace, value)
    if updated != value:
        return _interpolate(updated, properties, depth=depth + 1)
    return updated


def _dependencies(node: ET.Element | None) -> list[ET.Element]:
    return _children(node, "dependency")


def _child(node: ET.Element | None, name: str) -> ET.Element | None:
    if node is None:
        return None
    for child in list(node):
        if _local(child.tag) == name:
            return child
    return None


def _children(node: ET.Element | None, name: str) -> list[ET.Element]:
    if node is None:
        return []
    return [child for child in list(node) if _local(child.tag) == name]


def _local(tag: str) -> str:
    if tag.startswith("{"):
        return tag.rsplit("}", 1)[-1]
    return tag


def _text(node: ET.Element | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.strip()
