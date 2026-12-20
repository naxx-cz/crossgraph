"""Go module (go.mod) artifact and dependency extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies.coords import go_coordinate
from crossgraph.extract.dependencies.emit import depend_on_artifact, provide_artifact

MODULE_LINE = re.compile(r"^module\s+(\S+)", re.MULTILINE)
REQUIRE_SINGLE = re.compile(r"^require\s+(\S+)\s+(\S+)", re.MULTILINE)
REQUIRE_BLOCK = re.compile(r"^require\s*\((.*?)\)", re.MULTILINE | re.DOTALL)
REPLACE_SINGLE = re.compile(
    r"^replace\s+(\S+)(?:\s+(\S+))?\s+=>\s+(\S+)(?:\s+(\S+))?",
    re.MULTILINE,
)
REPLACE_BLOCK = re.compile(r"^replace\s*\((.*?)\)", re.MULTILINE | re.DOTALL)
REQUIRE_ITEM = re.compile(r"^(\S+)\s+(\S+)")
REPLACE_ITEM = re.compile(r"^(\S+)(?:\s+(\S+))?\s+=>\s+(\S+)(?:\s+(\S+))?")


def extract_gomod(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = _strip_comments(ctx.source)
    module_match = MODULE_LINE.search(source)
    module_path = module_match.group(1).strip().strip('"') if module_match else ""
    if module_path:
        provide_artifact(
            result,
            ctx,
            go_coordinate(module_path),
            ecosystem="go",
            name=module_path,
        )

    replacements = _replacements(source)
    seen: set[str] = set()
    for module, version, indirect in _requires(source):
        target = replacements.get(module, module)
        if _is_local_replace(target):
            target = module
        if target in seen:
            continue
        seen.add(target)
        depend_on_artifact(
            result,
            ctx,
            go_coordinate(target),
            ecosystem="go",
            name=target,
            version=version or None,
            scope="indirect" if indirect else "require",
            extra={"indirect": indirect, "replaced_from": module if target != module else None},
        )
    return result


def _requires(source: str) -> list[tuple[str, str, bool]]:
    found: list[tuple[str, str, bool]] = []
    for match in REQUIRE_SINGLE.finditer(source):
        found.append((match.group(1).strip('"'), match.group(2).strip('"'), False))
    for block in REQUIRE_BLOCK.finditer(source):
        for raw in block.group(1).splitlines():
            line = raw.strip()
            if not line:
                continue
            item = REQUIRE_ITEM.match(line)
            if not item:
                continue
            found.append((item.group(1).strip('"'), item.group(2).strip('"'), "indirect" in line))
    return found


def _replacements(source: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for match in REPLACE_SINGLE.finditer(source):
        mapping[match.group(1).strip('"')] = match.group(3).strip('"')
    for block in REPLACE_BLOCK.finditer(source):
        for raw in block.group(1).splitlines():
            line = raw.strip()
            if not line:
                continue
            item = REPLACE_ITEM.match(line)
            if item:
                mapping[item.group(1).strip('"')] = item.group(3).strip('"')
    return mapping


def _is_local_replace(target: str) -> bool:
    return target.startswith((".", "/", "\\")) or target.startswith("./") or ":\\" in target


def _strip_comments(source: str) -> str:
    lines = []
    for line in source.splitlines():
        if "//" in line:
            code, comment = line.split("//", 1)
            # Indirect lives in the comment, so preserve a flag token.
            line = f"{code} indirect" if "indirect" in comment else code
        lines.append(line)
    return "\n".join(lines)
