"""Parse and normalize Redis keys, Mongo/ES/S3 names, and call arguments."""

from __future__ import annotations

import re

PLACEHOLDER = "{}"

INTERP_PATTERNS = (
    re.compile(r"\$\{[^}]+\}"),
    re.compile(r"\$[A-Za-z_][\w]*"),
    re.compile(r"\{[^{}]+\}"),
    re.compile(r"%\([^)]+\)[#0\- +]*\d*(?:\.\d+)?[sdifouxXeEgGcr%]"),
    re.compile(r"%[#0\- +]*\d*(?:\.\d+)?[sdifouxXeEgGcr]"),
)

STRING_PREFIX = re.compile(r"(?:[fFrRbBuU$@]{1,3})")
IDENT = re.compile(r"[A-Za-z_][\w.]*")
ASSIGN_STRING = re.compile(
    r"""(?P<name>[A-Za-z_][\w]*)\s*(?::=|=)\s*(?P<expr>(?:[fFrRbBuU$@]{0,3})?(?:\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`))""",
)
FORMAT_CALL = re.compile(
    r"""(?:String\.format|fmt\.Sprintf|string\.Format|Sprintf)\s*\(""",
)


def skip_ws(source: str, index: int) -> int:
    while index < len(source) and source[index] in " \t\r\n":
        index += 1
    return index


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def normalize_redis_key(raw: str, *, channel: bool = False) -> str:
    key = (raw or "").strip().strip("'\"`")
    if not key:
        return ""
    for pattern in INTERP_PATTERNS:
        key = pattern.sub(PLACEHOLDER, key)
    key = re.sub(r"(?:\{\})+", PLACEHOLDER, key)
    key = key.strip()
    if not key or key == PLACEHOLDER:
        return ""
    if channel and not key.startswith("channel:"):
        key = f"channel:{key}"
    return key


def normalize_name(raw: str) -> str:
    return (raw or "").strip().strip("'\"`")


def collect_string_bindings(source: str) -> dict[str, str]:
    bindings: dict[str, str] = {}
    for match in ASSIGN_STRING.finditer(source):
        parsed = parse_string_literal(match.group("expr"), 0)
        if parsed is None:
            continue
        body, _end = parsed
        bindings[match.group("name")] = body
    return bindings


def parse_string_literal(source: str, index: int) -> tuple[str, int] | None:
    index = skip_ws(source, index)
    if index >= len(source):
        return None
    start = index
    prefix_match = STRING_PREFIX.match(source, index)
    if prefix_match and index + len(prefix_match.group(0)) < len(source) and source[
        index + len(prefix_match.group(0))
    ] in {'"', "'", "`"}:
        index += len(prefix_match.group(0))
    if index >= len(source) or source[index] not in {'"', "'", "`"}:
        return None
    quote = source[index]
    index += 1
    if source[start:index].endswith(quote * 3) or (
        index + 1 < len(source) and source[index] == quote and source[index + 1] == quote
    ):
        triple = quote * 3
        if source[index - 1 : index + 2] == triple or source[index : index + 2] == quote * 2:
            if source[index : index + 2] == quote * 2:
                index += 2
            end = source.find(triple, index)
            if end < 0:
                return None
            return source[index:end], end + 3
    chars: list[str] = []
    escape = False
    while index < len(source):
        char = source[index]
        if escape:
            chars.append(char)
            escape = False
            index += 1
            continue
        if char == "\\":
            escape = True
            index += 1
            continue
        if char == quote:
            return "".join(chars), index + 1
        chars.append(char)
        index += 1
    return None


def extract_balanced(source: str, open_index: int) -> tuple[str, int] | None:
    if open_index >= len(source) or source[open_index] not in "([{":
        return None
    opener = source[open_index]
    closer = {"(": ")", "[": "]", "{": "}"}[opener]
    depth = 0
    index = open_index
    quote: str | None = None
    escape = False
    while index < len(source):
        char = source[index]
        if quote is not None:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                quote = None
            index += 1
            continue
        if char in {'"', "'", "`"}:
            quote = char
            index += 1
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return source[open_index + 1 : index], index + 1
        index += 1
    return None


def split_args(arglist: str) -> list[str]:
    args: list[str] = []
    current: list[str] = []
    depth = 0
    quote: str | None = None
    escape = False
    for char in arglist:
        if quote is not None:
            current.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                quote = None
            continue
        if char in {'"', "'", "`"}:
            quote = char
            current.append(char)
            continue
        if char in "([{":
            depth += 1
            current.append(char)
            continue
        if char in ")]}":
            depth = max(0, depth - 1)
            current.append(char)
            continue
        if char == "," and depth == 0:
            args.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    tail = "".join(current).strip()
    if tail:
        args.append(tail)
    return args


def call_args_at(source: str, open_paren: int) -> list[str]:
    extracted = extract_balanced(source, open_paren)
    if extracted is None:
        return []
    body, _end = extracted
    return split_args(body)


def named_arg(args: list[str], *names: str) -> str | None:
    lowered = {name.lower() for name in names}
    for arg in args:
        if "=" not in arg and ":" not in arg:
            continue
        for sep in ("=", ":"):
            if sep not in arg:
                continue
            left, right = arg.split(sep, 1)
            if left.strip().lstrip("@").lower() in lowered:
                return right.strip()
    return None


def resolve_key_expr(
    expr: str,
    *,
    bindings: dict[str, str] | None = None,
    channel: bool = False,
) -> str:
    expr = (expr or "").strip()
    if not expr:
        return ""
    bindings = bindings or {}

    format_match = FORMAT_CALL.match(expr)
    if format_match:
        inner_open = expr.find("(", format_match.start())
        args = call_args_at(expr, inner_open) if inner_open >= 0 else []
        if args:
            return resolve_key_expr(args[0], bindings=bindings, channel=channel)

    if expr.endswith(".formatted") or ".formatted(" in expr:
        before = expr.split(".formatted", 1)[0].strip()
        return resolve_key_expr(before, bindings=bindings, channel=channel)

    parsed = parse_string_literal(expr, 0)
    if parsed is not None:
        body, end = parsed
        rest = expr[end:].strip()
        key = normalize_redis_key(body, channel=False)
        if rest.startswith("+") or rest.startswith("%"):
            key = _concat_key(expr, bindings)
        if channel:
            return normalize_redis_key(key, channel=True)
        return key

    if "+" in expr or expr.startswith("f") or "${" in expr:
        key = _concat_key(expr, bindings)
        if key:
            return normalize_redis_key(key, channel=channel)

    ident = IDENT.fullmatch(expr)
    if ident:
        bound = bindings.get(expr) or bindings.get(expr.split(".")[-1])
        if bound:
            return normalize_redis_key(bound, channel=channel)
        return ""

    # Named leftovers such as key="order:1"
    if "=" in expr:
        _left, right = expr.split("=", 1)
        return resolve_key_expr(right, bindings=bindings, channel=channel)
    return ""


def _concat_key(expr: str, bindings: dict[str, str]) -> str:
    parts: list[str] = []
    index = 0
    while index < len(expr):
        index = skip_ws(expr, index)
        if index >= len(expr):
            break
        if expr[index] in "+%":
            index += 1
            continue
        parsed = parse_string_literal(expr, index)
        if parsed is not None:
            body, end = parsed
            parts.append(normalize_redis_key(body) or body)
            index = end
            continue
        ident = IDENT.match(expr, index)
        if ident:
            name = ident.group(0)
            bound = bindings.get(name) or bindings.get(name.split(".")[-1])
            if bound:
                parts.append(normalize_redis_key(bound) or bound)
            else:
                parts.append(PLACEHOLDER)
            index = ident.end()
            continue
        # Skip unknown tokens such as method calls used as dynamic segments.
        if expr[index] in "([{":
            extracted = extract_balanced(expr, index)
            if extracted is None:
                break
            parts.append(PLACEHOLDER)
            index = extracted[1]
            continue
        index += 1
    joined = "".join(parts)
    return normalize_redis_key(joined)


def first_stringish_arg(
    args: list[str],
    *,
    skip_context: bool = False,
    bindings: dict[str, str] | None = None,
    channel: bool = False,
    names: tuple[str, ...] = (),
) -> str:
    if names:
        named = named_arg(args, *names)
        if named:
            return resolve_key_expr(named, bindings=bindings, channel=channel)
    positional = [arg for arg in args if not _is_named(arg)]
    if skip_context and positional:
        first = positional[0].strip()
        if (
            first in {"ctx", "context", "c"}
            or first.endswith("Ctx")
            or first.endswith("Context")
            or first.lower() in {"ctx", "context", "c", "todo"}
            or first.startswith("context.")
            or first.startswith("ctx")
        ):
            positional = positional[1:]
    if not positional:
        return ""
    return resolve_key_expr(positional[0], bindings=bindings, channel=channel)


def _is_named(arg: str) -> bool:
    stripped = arg.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        return False
    if "=" in stripped:
        left = stripped.split("=", 1)[0].strip()
        return bool(IDENT.fullmatch(left))
    return False


def object_string_field(fragment: str, *names: str) -> str:
    for name in names:
        pattern = re.compile(
            rf"""(?:^|[,{{\s]){re.escape(name)}\s*[:=]\s*(?P<expr>(?:[fFrRbBuU$@]{{0,3}})?(?:\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|[A-Za-z_][\w.]*))""",
        )
        match = pattern.search(fragment)
        if match:
            return match.group("expr")
    return ""
