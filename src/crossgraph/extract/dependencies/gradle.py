"""Gradle Groovy/Kotlin DSL, settings, and version-catalog extraction."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies.coords import maven_coordinate
from crossgraph.extract.dependencies.emit import depend_on_artifact, import_bom, provide_artifact

GRADLE_NAMES = {
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
}
CATALOG_NAME = "libs.versions.toml"
CONFIGURATIONS = (
    "implementation",
    "api",
    "compileOnly",
    "compileOnlyApi",
    "runtimeOnly",
    "annotationProcessor",
    "kapt",
    "ksp",
    "testImplementation",
    "testCompileOnly",
    "testRuntimeOnly",
    "classpath",
    "developmentOnly",
    "runtimeClasspath",
)
BOM_CONFIGS = ("platform", "enforcedPlatform")
STRING = r"""['\"]([^'\"]+)['\"]"""
COORD_CALL = re.compile(
    rf"""\b(?P<config>{"|".join(CONFIGURATIONS + BOM_CONFIGS)})\s*(?:\(\s*)?(?:(?P<bom>platform|enforcedPlatform)\s*\(\s*)?{STRING}""",
)
MAP_CALL = re.compile(
    rf"""\b(?P<config>{"|".join(CONFIGURATIONS)})\s*\(\s*(?:(?P<bom>platform|enforcedPlatform)\s*\(\s*)?group\s*:\s*{STRING}\s*,\s*name\s*:\s*{STRING}(?:\s*,\s*version\s*:\s*{STRING})?""",
)
CATALOG_CALL = re.compile(
    rf"""\b(?P<config>{"|".join(CONFIGURATIONS + BOM_CONFIGS)})\s*(?:\(\s*)?(?:(?P<bom>platform|enforcedPlatform)\s*\(\s*)?libs\.(?P<alias>[A-Za-z0-9_.]+)""",
)
GROUP_ASSIGN = re.compile(rf"""\bgroup\s*(?:=|\()\s*{STRING}""")
VERSION_ASSIGN = re.compile(rf"""\bversion\s*(?:=|\()\s*{STRING}""")
ROOT_NAME = re.compile(rf"""\brootProject\.name\s*=\s*{STRING}""")


def is_gradle_file(path: Path, relative_path: str = "") -> bool:
    name = path.name
    if name in GRADLE_NAMES or name == CATALOG_NAME:
        return True
    relative = relative_path.replace("\\", "/")
    return relative.endswith("/gradle/libs.versions.toml") or relative == "gradle/libs.versions.toml"


def extract_gradle(ctx: FileContext) -> Extraction:
    result = Extraction()
    name = ctx.path.name
    if name == CATALOG_NAME or ctx.relative_path.replace("\\", "/").endswith("gradle/libs.versions.toml"):
        result.extend(_extract_catalog(ctx))
        return result
    if name.startswith("settings.gradle"):
        result.extend(_extract_settings(ctx))
        return result
    if name.startswith("build.gradle"):
        result.extend(_extract_build(ctx))
    return result


def _extract_settings(ctx: FileContext) -> Extraction:
    # Settings files name the Gradle root project; the matching build file publishes it.
    _ = ctx
    return Extraction()


def _extract_build(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = _strip_comments(ctx.source)
    props = _gradle_properties(ctx)
    group = _first(GROUP_ASSIGN, source) or props.get("group") or ""
    version = _first(VERSION_ASSIGN, source) or props.get("version") or ""
    artifact = _root_project_name(ctx) or ctx.path.parent.name or ctx.repo
    catalog = _load_catalog(ctx)
    if group and artifact:
        provide_artifact(
            result,
            ctx,
            maven_coordinate(group, artifact),
            ecosystem="maven",
            name=artifact,
            version=version or None,
            packaging="jar",
            extra={"group_id": group, "artifact_id": artifact, "build": "gradle"},
        )

    seen: set[tuple[str, str, str]] = set()
    for match in COORD_CALL.finditer(source):
        raw = match.group(3)
        parsed = _parse_maven_coord(raw)
        if parsed is None:
            continue
        bom = bool(match.group("bom") or match.group("config") in BOM_CONFIGS)
        _emit_dep(result, ctx, parsed, match.group("config"), bom, seen)

    for match in MAP_CALL.finditer(source):
        group_id, artifact_id, dep_version = match.group(3), match.group(4), match.group(5) or ""
        bom = bool(match.group("bom"))
        _emit_dep(
            result,
            ctx,
            (group_id, artifact_id, dep_version),
            match.group("config"),
            bom,
            seen,
        )

    for match in CATALOG_CALL.finditer(source):
        alias = match.group("alias")
        parsed = _resolve_catalog_alias(catalog, alias)
        if parsed is None:
            continue
        bom = bool(match.group("bom") or match.group("config") in BOM_CONFIGS)
        _emit_dep(result, ctx, parsed, match.group("config"), bom, seen)
    return result


def _extract_catalog(ctx: FileContext) -> Extraction:
    result = Extraction()
    catalog = _parse_catalog_text(ctx.source)
    seen: set[tuple[str, str, str]] = set()
    for alias, parsed in catalog.get("libraries", {}).items():
        group_id, artifact_id, version = parsed
        _emit_dep(
            result,
            ctx,
            (group_id, artifact_id, version),
            f"catalog:{alias}",
            False,
            seen,
        )
    return result


def _emit_dep(
    result: Extraction,
    ctx: FileContext,
    parsed: tuple[str, str, str],
    scope: str,
    bom: bool,
    seen: set[tuple[str, str, str]],
) -> None:
    group_id, artifact_id, version = parsed
    if not group_id or not artifact_id:
        return
    key = (group_id, artifact_id, scope)
    if key in seen:
        return
    seen.add(key)
    coordinate = maven_coordinate(group_id, artifact_id)
    extra = {"group_id": group_id, "artifact_id": artifact_id, "build": "gradle"}
    if bom:
        import_bom(
            result,
            ctx,
            coordinate,
            ecosystem="maven",
            name=artifact_id,
            version=version or None,
            scope=scope if scope in BOM_CONFIGS else "platform",
            extra=extra,
        )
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


def _parse_maven_coord(raw: str) -> tuple[str, str, str] | None:
    value = raw.strip()
    if not value or value.startswith("project") or "/" in value:
        return None
    parts = value.split(":")
    if len(parts) < 2:
        return None
    group_id, artifact_id = parts[0].strip(), parts[1].strip()
    version = parts[2].strip() if len(parts) >= 3 else ""
    if not group_id or not artifact_id:
        return None
    return group_id, artifact_id, version


def _load_catalog(ctx: FileContext) -> dict[str, dict[str, tuple[str, str, str]]]:
    candidates = [
        ctx.repo_root / "gradle" / CATALOG_NAME,
        ctx.path.parent / "gradle" / CATALOG_NAME,
        ctx.path.parent / CATALOG_NAME,
    ]
    for path in candidates:
        if path.is_file():
            try:
                return _parse_catalog_text(path.read_text(encoding="utf-8"))
            except OSError:
                continue
    return {"libraries": {}, "versions": {}}


def _parse_catalog_text(source: str) -> dict[str, dict[str, tuple[str, str, str]] | dict[str, str]]:
    try:
        data = tomllib.loads(source)
    except tomllib.TOMLDecodeError:
        return {"libraries": {}, "versions": {}}
    versions = {
        str(key): str(value)
        for key, value in (data.get("versions") or {}).items()
        if isinstance(value, str)
    }
    libraries: dict[str, tuple[str, str, str]] = {}
    for alias, spec in (data.get("libraries") or {}).items():
        parsed = _library_spec(spec, versions)
        if parsed:
            libraries[str(alias)] = parsed
    return {"libraries": libraries, "versions": versions}


def _library_spec(spec: object, versions: dict[str, str]) -> tuple[str, str, str] | None:
    if isinstance(spec, str):
        return _parse_maven_coord(spec)
    if not isinstance(spec, dict):
        return None
    module = str(spec.get("module") or "")
    group_id = str(spec.get("group") or "")
    artifact_id = str(spec.get("name") or "")
    version = ""
    if module:
        parsed = _parse_maven_coord(module if module.count(":") >= 2 else f"{module}:")
        if parsed:
            group_id, artifact_id, version = parsed
    version_value = spec.get("version")
    if isinstance(version_value, str):
        version = version_value
    elif isinstance(version_value, dict):
        ref = str(version_value.get("ref") or "")
        version = versions.get(ref, version)
    version_ref = spec.get("version.ref")
    if isinstance(version_ref, str):
        version = versions.get(version_ref, version)
    if group_id and artifact_id:
        return group_id, artifact_id, version
    return None


def _resolve_catalog_alias(
    catalog: dict[str, dict[str, tuple[str, str, str]] | dict[str, str]],
    alias: str,
) -> tuple[str, str, str] | None:
    libraries = catalog.get("libraries") or {}
    if not isinstance(libraries, dict):
        return None
    wanted = alias.replace("-", ".").replace("_", ".")
    for key, value in libraries.items():
        accessor = str(key).replace("-", ".").replace("_", ".")
        if accessor == wanted and isinstance(value, tuple):
            return value
    return None


def _root_project_name(ctx: FileContext) -> str:
    for directory in [ctx.path.parent, ctx.repo_root]:
        for name in ("settings.gradle.kts", "settings.gradle"):
            path = directory / name
            if not path.is_file():
                continue
            try:
                match = ROOT_NAME.search(path.read_text(encoding="utf-8"))
            except OSError:
                continue
            if match:
                return match.group(1).strip()
    return ""


def _gradle_properties(ctx: FileContext) -> dict[str, str]:
    props: dict[str, str] = {}
    for directory in [ctx.repo_root, ctx.path.parent]:
        path = directory / "gradle.properties"
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            props[key.strip()] = value.strip()
    return props


def _first(pattern: re.Pattern[str], source: str) -> str:
    match = pattern.search(source)
    return match.group(1).strip() if match else ""


def _strip_comments(source: str) -> str:
    without_block = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    lines = []
    for line in without_block.splitlines():
        if "//" in line:
            line = line.split("//", 1)[0]
        lines.append(line)
    return "\n".join(lines)
