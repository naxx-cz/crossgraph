"""Shared text helpers for JS/TS web extractors."""

from __future__ import annotations

import re
from pathlib import Path

from crossgraph.extract.base import FileContext
from crossgraph.http_paths import join_http_paths
from crossgraph.ids import symbol_id
from crossgraph.models import SymbolKind

STRING_CONST = re.compile(
    r"""(?:export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_][\w]*)\s*=\s*[\"'`](?P<value>[^\"'`]+)[\"'`]"""
)
NAMED_IMPORT = re.compile(
    r"""import\s+(?:type\s+)?\{(?P<names>[^}]+)\}\s+from\s+[\"'](?P<mod>[^\"']+)[\"']"""
)
FUNC_DECL = re.compile(
    r"""(?:export\s+)?(?:async\s+)?function\s+(?P<name>[A-Za-z_][\w]*)\s*\("""
)
CONST_FN = re.compile(
    r"""(?:export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_][\w]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_][\w]*)\s*=>"""
)
CLASS_DECL = re.compile(r"""(?:export\s+)?class\s+(?P<name>[A-Za-z_][\w]*)""")
METHOD_DECL = re.compile(
    r"""(?:public|private|protected|async|static|\s)*(?P<name>[A-Za-z_][\w]*)\s*\([^;]*\)\s*(?::\s*[^{]+)?\{"""
)
TEMPLATE_NAME = re.compile(r"""\$\{([A-Za-z_][\w]*)\}""")
IMPORT_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def collect_string_constants(ctx: FileContext) -> dict[str, str]:
    constants = _constants_from_source(ctx.source)
    for match in NAMED_IMPORT.finditer(ctx.source):
        module = match.group("mod")
        if not module.startswith("."):
            continue
        imported = _load_imported_constants(ctx, module)
        for raw_name in match.group("names").split(","):
            piece = raw_name.strip()
            if not piece or piece.startswith("type "):
                continue
            local = piece.split(" as ")[-1].strip()
            original = piece.split(" as ")[0].replace("type ", "").strip()
            if original in imported:
                constants.setdefault(local, imported[original])
    return constants


def resolve_url_expr(expr: str, constants: dict[str, str]) -> str | None:
    value = expr.strip().rstrip(",")
    if not value:
        return None
    if value[0] in {"'", '"', "`"} and value[-1] == value[0] and len(value) >= 2:
        return interpolate_template(value[1:-1], constants)
    if re.fullmatch(r"[A-Za-z_][\w.]*", value):
        return constants.get(value.split(".")[-1])
    return None


def interpolate_template(template: str, constants: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        return constants.get(name, match.group(0))

    return TEMPLATE_NAME.sub(replace, template)


def join_prefix(prefix: str | None, path: str | None) -> str:
    return join_http_paths(prefix, path)


def enclosing_caller_ids(ctx: FileContext, index: int) -> list[str]:
    """Return candidate symbol ids for the callable that owns ``index``."""
    prefix = ctx.source[:index]
    class_name = _last_match(CLASS_DECL, prefix)
    function_name = _last_callable_name(prefix)
    ids: list[str] = []
    if function_name and class_name and _callable_inside_class(prefix, class_name, function_name):
        ids.append(
            symbol_id(
                ctx.repo,
                ctx.relative_path,
                f"{class_name}.{function_name}",
                str(SymbolKind.METHOD),
            )
        )
        ids.append(
            symbol_id(ctx.repo, ctx.relative_path, function_name, str(SymbolKind.METHOD))
        )
    if function_name:
        ids.append(
            symbol_id(ctx.repo, ctx.relative_path, function_name, str(SymbolKind.FUNCTION))
        )
        ids.append(
            symbol_id(ctx.repo, ctx.relative_path, function_name, str(SymbolKind.METHOD))
        )
    # Preserve order while dropping duplicates.
    seen: set[str] = set()
    unique: list[str] = []
    for item in ids:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _constants_from_source(source: str) -> dict[str, str]:
    return {match.group("name"): match.group("value") for match in STRING_CONST.finditer(source)}


def _load_imported_constants(ctx: FileContext, module: str) -> dict[str, str]:
    base = (ctx.path.parent / module).resolve()
    candidates = [base]
    if base.suffix.lower() not in IMPORT_EXTENSIONS:
        candidates.extend(Path(str(base) + ext) for ext in IMPORT_EXTENSIONS)
        candidates.extend(base / f"index{ext}" for ext in IMPORT_EXTENSIONS)
    repo_root = ctx.repo_root.resolve()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if not resolved.is_file():
            continue
        if repo_root not in resolved.parents and resolved != repo_root:
            continue
        try:
            source = resolved.read_text(encoding="utf-8")
        except OSError:
            continue
        return _constants_from_source(source)
    return {}


def _last_match(pattern: re.Pattern[str], text: str) -> str | None:
    last = None
    for match in pattern.finditer(text):
        last = match.group("name")
    return last


def _last_callable_name(text: str) -> str | None:
    last_index = -1
    last_name = None
    for pattern in (FUNC_DECL, CONST_FN, METHOD_DECL):
        for match in pattern.finditer(text):
            name = match.group("name")
            if name in {"if", "for", "while", "switch", "catch", "function", "return"}:
                continue
            if match.start() >= last_index:
                last_index = match.start()
                last_name = name
    return last_name


def _callable_inside_class(prefix: str, class_name: str, function_name: str) -> bool:
    class_pos = prefix.rfind(f"class {class_name}")
    if class_pos < 0:
        return False
    return function_name in prefix[class_pos:]
