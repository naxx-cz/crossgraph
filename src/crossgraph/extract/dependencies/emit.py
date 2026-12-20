"""Helpers for emitting shared artifact nodes and manifest edges."""

from __future__ import annotations

from typing import Any

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies.coords import artifact_display_name
from crossgraph.ids import artifact_id, file_id
from crossgraph.models import Edge, EdgeKind, Node, NodeKind


def owner_id(ctx: FileContext) -> str:
    return file_id(ctx.repo, ctx.relative_path)


def add_artifact(
    result: Extraction,
    coordinate: str,
    *,
    ecosystem: str,
    name: str | None = None,
    version: str | None = None,
    packaging: str | None = None,
    is_bom: bool = False,
    extra: dict[str, Any] | None = None,
) -> Node | None:
    coordinate = coordinate.strip()
    if not coordinate or coordinate.endswith(":"):
        return None
    display = (name or artifact_display_name(coordinate)).strip() or coordinate
    payload: dict[str, Any] = {
        "ecosystem": ecosystem,
        "coordinate": coordinate,
    }
    if is_bom:
        payload["is_bom"] = True
    if version:
        payload["version"] = version
    if packaging:
        payload["packaging"] = packaging
    if extra:
        payload.update(extra)
    node_id = artifact_id(coordinate)
    for existing in result.nodes:
        if existing.id == node_id:
            merged = {**existing.extra, **payload}
            merged["is_bom"] = bool(existing.extra.get("is_bom") or payload.get("is_bom"))
            existing.extra = merged
            if version and not existing.extra.get("version"):
                existing.extra["version"] = version
            return existing
    node = Node(
        id=node_id,
        kind=NodeKind.ARTIFACT,
        name=display,
        qualified_name=coordinate,
        extra=payload,
    )
    result.nodes.append(node)
    return node


def provide_artifact(
    result: Extraction,
    ctx: FileContext,
    coordinate: str,
    *,
    ecosystem: str,
    name: str | None = None,
    version: str | None = None,
    packaging: str | None = None,
    is_bom: bool = False,
    extra: dict[str, Any] | None = None,
) -> Node | None:
    node = add_artifact(
        result,
        coordinate,
        ecosystem=ecosystem,
        name=name,
        version=version,
        packaging=packaging,
        is_bom=is_bom,
        extra=extra,
    )
    if node is None:
        return None
    edge_extra: dict[str, Any] = {"ecosystem": ecosystem, "coordinate": coordinate}
    if version:
        edge_extra["version"] = version
    if packaging:
        edge_extra["packaging"] = packaging
    if is_bom:
        edge_extra["is_bom"] = True
    result.edges.append(
        Edge(
            src=owner_id(ctx),
            dst=node.id,
            kind=EdgeKind.PROVIDES_ARTIFACT,
            extra=edge_extra,
        )
    )
    return node


def depend_on_artifact(
    result: Extraction,
    ctx: FileContext,
    coordinate: str,
    *,
    ecosystem: str,
    name: str | None = None,
    version: str | None = None,
    scope: str | None = None,
    is_bom: bool = False,
    extra: dict[str, Any] | None = None,
) -> Node | None:
    node = add_artifact(
        result,
        coordinate,
        ecosystem=ecosystem,
        name=name,
        version=version,
        is_bom=is_bom,
        extra=extra,
    )
    if node is None:
        return None
    edge_extra: dict[str, Any] = {"ecosystem": ecosystem, "coordinate": coordinate}
    if version:
        edge_extra["version"] = version
    if scope:
        edge_extra["scope"] = scope
    result.edges.append(
        Edge(
            src=owner_id(ctx),
            dst=node.id,
            kind=EdgeKind.DEPENDS_ON_ARTIFACT,
            extra=edge_extra,
        )
    )
    return node


def import_bom(
    result: Extraction,
    ctx: FileContext,
    coordinate: str,
    *,
    ecosystem: str,
    name: str | None = None,
    version: str | None = None,
    scope: str | None = "import",
    extra: dict[str, Any] | None = None,
) -> Node | None:
    node = add_artifact(
        result,
        coordinate,
        ecosystem=ecosystem,
        name=name,
        version=version,
        packaging="pom" if ecosystem == "maven" else None,
        is_bom=True,
        extra=extra,
    )
    if node is None:
        return None
    edge_extra: dict[str, Any] = {"ecosystem": ecosystem, "coordinate": coordinate}
    if version:
        edge_extra["version"] = version
    if scope:
        edge_extra["scope"] = scope
    result.edges.append(
        Edge(
            src=owner_id(ctx),
            dst=node.id,
            kind=EdgeKind.IMPORTS_BOM,
            extra=edge_extra,
        )
    )
    return node
