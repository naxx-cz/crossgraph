"""Spring MVC / WebFlux, OpenFeign, and Spring HTTP client extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, line_of
from crossgraph.extract.jvm.config import load_application_properties, resolve_placeholders
from crossgraph.extract.treesitter import (
    child_by_field,
    get_grammar,
    node_text,
    parse_source,
    start_line,
    walk,
)
from crossgraph.http_paths import join_http_paths

MAPPING_METHODS = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "PatchMapping": "PATCH",
    "DeleteMapping": "DELETE",
    "RequestMapping": "ANY",
    "GetExchange": "GET",
    "PostExchange": "POST",
    "PutExchange": "PUT",
    "PatchExchange": "PATCH",
    "DeleteExchange": "DELETE",
    "HttpExchange": "ANY",
}
EXCHANGE_ANNOTATIONS = {
    "HttpExchange",
    "GetExchange",
    "PostExchange",
    "PutExchange",
    "PatchExchange",
    "DeleteExchange",
}
CONTROLLER_MARKERS = {"RestController", "Controller"}
CLIENT_TYPE_MARKERS = {"FeignClient", *EXCHANGE_ANNOTATIONS}
JAVA_TYPES = {
    "class_declaration",
    "interface_declaration",
    "record_declaration",
    "enum_declaration",
}
JAVA_METHODS = {"method_declaration", "constructor_declaration"}
KOTLIN_TYPES = {"class_declaration", "object_declaration"}
KOTLIN_METHODS = {"function_declaration"}
REST_TEMPLATE_VERBS = {
    "getforobject": "GET",
    "getforentity": "GET",
    "postforobject": "POST",
    "postforentity": "POST",
    "patchforobject": "PATCH",
    "put": "PUT",
    "delete": "DELETE",
    "exchange": "GET",
    "execute": "GET",
}
FLUENT_VERBS = {
    "get": "GET",
    "post": "POST",
    "put": "PUT",
    "patch": "PATCH",
    "delete": "DELETE",
    "head": "HEAD",
    "options": "OPTIONS",
    "method": "GET",
}
ROUTE_VERBS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
HTTP_METHOD_TOKEN = re.compile(
    r"(?:RequestMethod|HttpMethod)\s*\.\s*(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)"
    r"|(?<![\w.])(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)(?![\w])"
)
STRING_CONST = re.compile(
    r"""(?:(?:public|protected|private|static|final|const|lateinit)\s+)*"""
    r"""(?:String|val|var)\s+([A-Za-z_][\w]*)\s*=\s*("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
)
TYPE_DECL = re.compile(
    r"(?:public|protected|private|abstract|final|sealed|open|data|inner|\s)*"
    r"(?:class|interface|record|enum|object)\b"
)
METHOD_DECL = re.compile(
    r"(?:public|protected|private|static|final|default|synchronized|abstract|open|override|\s)*"
    r"(?:[\w.<>,\[\]?]+\s+)+[A-Za-z_][\w]*\s*\(|fun\s+[A-Za-z_][\w]*\s*\("
)
SPRING_HINTS = (
    "org.springframework",
    "@RestController",
    "@FeignClient",
    "@HttpExchange",
    "@GetMapping",
    "@PostMapping",
    "@PutMapping",
    "@PatchMapping",
    "@DeleteMapping",
    "@RequestMapping",
    "@GetExchange",
    "RestTemplate",
    "RestClient",
    "RouterFunction",
    "RouterFunctions",
)


@dataclass
class AnnArgs:
    positional: list[str | list[str]] = field(default_factory=list)
    named: dict[str, str | list[str]] = field(default_factory=dict)


@dataclass
class Mapping:
    paths: list[str]
    methods: list[str]
    line: int


def extract_spring_http(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if ctx.language not in {"java", "kotlin"} or not _looks_like_spring(source):
        return
    properties = _properties_for(ctx.repo_root)
    constants = _collect_constants(ctx)
    types = _parse_types(ctx)
    context_path = _context_path(properties)
    emitted_clients: set[tuple[int, str, str]] = set()

    for type_info in types:
        role = _type_role(type_info)
        if role is None:
            continue
        class_mapping = _class_mapping(type_info, constants, properties)
        prefixes = class_mapping.paths or [""]
        class_methods = class_mapping.methods
        client_base = _client_base_url(type_info, constants, properties)
        for method in type_info.methods:
            mapping = _method_mapping(method, constants, properties, class_methods)
            if mapping is None:
                continue
            for prefix in prefixes:
                for path in mapping.paths:
                    full = join_http_paths(prefix, path)
                    if role == "server":
                        full = join_http_paths(context_path, full) if context_path else full
                    else:
                        full = _join_client_url(client_base, full)
                    for http_method in mapping.methods:
                        if role == "server":
                            add_endpoint(result, ctx, http_method, full, mapping.line, "spring")
                        else:
                            client_method = "GET" if http_method == "ANY" else http_method
                            add_client_call(
                                result,
                                ctx,
                                client_method,
                                full,
                                mapping.line,
                                "feign"
                                if "FeignClient" in type_info.annotations
                                else "spring-http",
                            )

    _extract_functional_routes(ctx, result, constants, properties, context_path)
    _extract_http_clients(ctx, result, constants, properties, emitted_clients)


def _looks_like_spring(source: str) -> bool:
    if any(hint in source for hint in SPRING_HINTS):
        return True
    return "@Controller" in source and ("@RequestMapping" in source or "springframework" in source)


@lru_cache(maxsize=32)
def _properties_for(repo_root: Path) -> dict[str, str]:
    try:
        return load_application_properties(repo_root)
    except OSError:
        return {}


def _context_path(properties: dict[str, str]) -> str:
    for key in (
        "server.servlet.context-path",
        "server.servlet.contextPath",
        "spring.webflux.base-path",
        "spring.webflux.basePath",
    ):
        value = properties.get(key, "").strip()
        if value:
            return value
    return ""


def _collect_constants(ctx: FileContext) -> dict[str, str]:
    constants: dict[str, str] = {}
    grammar_name = "kotlin" if ctx.language == "kotlin" else "java"
    grammar = get_grammar(grammar_name)
    if grammar is not None:
        tree = parse_source(grammar, ctx.source_bytes)
        for node in walk(tree.root_node):
            if ctx.language == "kotlin" and node.type == "property_declaration":
                name, value = _kotlin_property_constant(node, ctx.source_bytes, constants)
            elif ctx.language != "kotlin" and node.type == "field_declaration":
                name, value = _java_field_constant(node, ctx.source_bytes, constants)
            else:
                continue
            if name and value is not None:
                constants[name] = value
        if constants:
            return constants
    for match in STRING_CONST.finditer(ctx.source):
        constants[match.group(1)] = _unquote(match.group(2)) or ""
    return constants


def _java_field_constant(
    node: object,
    source: bytes,
    constants: dict[str, str],
) -> tuple[str | None, str | None]:
    type_node = child_by_field(node, "type")  # type: ignore[arg-type]
    if type_node is None or node_text(type_node, source) not in {"String", "java.lang.String"}:
        return None, None
    for child in node.children:  # type: ignore[attr-defined]
        if child.type != "variable_declarator":
            continue
        name_node = child_by_field(child, "name")
        value_node = child_by_field(child, "value")
        name = node_text(name_node, source)
        value = _eval_string_node(value_node, source, constants)
        return name or None, value
    return None, None


def _kotlin_property_constant(
    node: object,
    source: bytes,
    constants: dict[str, str],
) -> tuple[str | None, str | None]:
    name = ""
    value_node = None
    for child in node.children:  # type: ignore[attr-defined]
        if child.type == "variable_declaration":
            for inner in child.children:
                if inner.type in {"identifier", "simple_identifier"}:
                    name = node_text(inner, source)
        elif child.type in {"string_literal", "binary_expression", "identifier"}:
            value_node = child
    if not name:
        return None, None
    return name, _eval_string_node(value_node, source, constants)


def _eval_string_node(
    node: object | None,
    source: bytes,
    constants: dict[str, str],
) -> str | None:
    if node is None:
        return None
    kind = node.type  # type: ignore[attr-defined]
    text = node_text(node, source)  # type: ignore[arg-type]
    if kind in {"string_literal", "string"}:
        return _unquote(text)
    if kind in {"identifier", "simple_identifier"}:
        return constants.get(text)
    if kind == "binary_expression" and "+" in text:
        parts: list[str] = []
        for child in node.children:  # type: ignore[attr-defined]
            if child.type == "+":
                continue
            piece = _eval_string_node(child, source, constants)
            if piece is None:
                return None
            parts.append(piece)
        return "".join(parts) if parts else None
    if kind == "parenthesized_expression":
        named = [child for child in node.children if child.is_named]  # type: ignore[attr-defined]
        if len(named) == 1:
            return _eval_string_node(named[0], source, constants)
    return None


def _unquote(text: str) -> str | None:
    value = text.strip()
    if len(value) >= 2 and value[0] in {'"', "'"} and value[-1] == value[0]:
        inner = value[1:-1]
        return (
            inner.replace("\\$", "$").replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
        )
    return None


@dataclass
class MethodInfo:
    annotations: dict[str, str]
    line: int


@dataclass
class TypeInfo:
    annotations: dict[str, str]
    methods: list[MethodInfo]
    line: int


def _parse_types(ctx: FileContext) -> list[TypeInfo]:
    grammar_name = "kotlin" if ctx.language == "kotlin" else "java"
    grammar = get_grammar(grammar_name)
    # The Kotlin grammar often misparses annotated classes as expressions, so
    # annotation extraction uses the balanced-paren scanner for Kotlin sources.
    if grammar is None or ctx.language == "kotlin":
        return _parse_types_regex(ctx.source)
    tree = parse_source(grammar, ctx.source_bytes)
    type_kinds = KOTLIN_TYPES if ctx.language == "kotlin" else JAVA_TYPES
    method_kinds = KOTLIN_METHODS if ctx.language == "kotlin" else JAVA_METHODS
    types: list[TypeInfo] = []
    for node in walk(tree.root_node):
        if node.type not in type_kinds:
            continue
        annotations = _annotations_from_node(node, ctx.source_bytes)
        methods: list[MethodInfo] = []
        body = child_by_field(node, "body") or _first_child(node, {"class_body", "enum_body"})
        if body is not None:
            for child in body.children:
                target = child
                if child.type == "enum_constant":
                    continue
                if child.type not in method_kinds:
                    # Kotlin / Java may wrap members; look one level down for methods.
                    nested = _first_child(child, method_kinds)
                    if nested is None:
                        continue
                    target = nested
                methods.append(
                    MethodInfo(
                        annotations=_annotations_from_node(target, ctx.source_bytes),
                        line=start_line(target),
                    )
                )
        types.append(TypeInfo(annotations=annotations, methods=methods, line=start_line(node)))
    return types or _parse_types_regex(ctx.source)


def _first_child(node: object, kinds: set[str]) -> object | None:
    for child in node.children:  # type: ignore[attr-defined]
        if child.type in kinds:
            return child
    return None


def _annotations_from_node(node: object, source: bytes) -> dict[str, str]:
    found: dict[str, str] = {}
    modifiers = child_by_field(node, "modifiers") or _first_child(  # type: ignore[arg-type]
        node, {"modifiers"}
    )
    if modifiers is None:
        return found
    for child in modifiers.children:  # type: ignore[attr-defined]
        if child.type not in {"annotation", "marker_annotation"}:
            continue
        name, args = _split_annotation(node_text(child, source))
        if name:
            found[name] = args
    return found


def _parse_types_regex(source: str) -> list[TypeInfo]:
    annotations = list(_iter_annotation_spans(source))
    types: list[TypeInfo] = []
    index = 0
    while index < len(annotations):
        group = [annotations[index]]
        cursor = index + 1
        while cursor < len(annotations) and _only_annotations_between(
            source, group[-1][3], annotations[cursor][2]
        ):
            group.append(annotations[cursor])
            cursor += 1
        after = source[group[-1][3] :]
        stripped = after.lstrip()
        if TYPE_DECL.match(stripped):
            methods: list[MethodInfo] = []
            next_type_at = _next_type_annotation_start(source, annotations, cursor)
            method_index = cursor
            while method_index < len(annotations) and annotations[method_index][2] < next_type_at:
                method_group = [annotations[method_index]]
                look = method_index + 1
                while look < len(annotations) and _only_annotations_between(
                    source, method_group[-1][3], annotations[look][2]
                ):
                    method_group.append(annotations[look])
                    look += 1
                rest = source[method_group[-1][3] :].lstrip()
                if METHOD_DECL.match(rest) or rest.startswith("fun "):
                    methods.append(
                        MethodInfo(
                            annotations={name: args for name, args, _s, _e in method_group},
                            line=line_of(source, method_group[0][2]),
                        )
                    )
                method_index = look
            types.append(
                TypeInfo(
                    annotations={name: args for name, args, _s, _e in group},
                    methods=methods,
                    line=line_of(source, group[0][2]),
                )
            )
            index = method_index
            continue
        index = cursor
    return types


def _next_type_annotation_start(
    source: str,
    annotations: list[tuple[str, str, int, int]],
    start_index: int,
) -> int:
    index = start_index
    while index < len(annotations):
        group_end = annotations[index][3]
        look = index + 1
        while look < len(annotations) and _only_annotations_between(
            source, annotations[look - 1][3], annotations[look][2]
        ):
            group_end = annotations[look][3]
            look += 1
        if TYPE_DECL.match(source[group_end:].lstrip()):
            return annotations[index][2]
        index = look
    return len(source)


def _iter_annotation_spans(source: str) -> list[tuple[str, str, int, int]]:
    found: list[tuple[str, str, int, int]] = []
    index = 0
    while True:
        start = source.find("@", index)
        if start < 0:
            break
        match = re.match(r"@([A-Za-z_][\w.]*)", source[start:])
        if not match:
            index = start + 1
            continue
        name = match.group(1).split(".")[-1]
        cursor = start + match.end()
        while cursor < len(source) and source[cursor].isspace():
            cursor += 1
        args = ""
        end = cursor
        if cursor < len(source) and source[cursor] == "(":
            close = _matching_paren(source, cursor)
            if close < 0:
                index = start + 1
                continue
            args = source[cursor + 1 : close]
            end = close + 1
        found.append((name, args, start, end))
        index = end
    return found


def _matching_paren(source: str, open_index: int) -> int:
    depth = 0
    in_string: str | None = None
    escape = False
    for index in range(open_index, len(source)):
        char = source[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == in_string:
                in_string = None
            continue
        if char in {'"', "'"}:
            in_string = char
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _only_annotations_between(source: str, start: int, end: int) -> bool:
    between = source[start:end]
    return bool(re.fullmatch(r"\s*", between))


def _split_annotation(text: str) -> tuple[str, str]:
    value = text.strip()
    if value.startswith("@"):
        value = value[1:]
    match = re.match(r"([A-Za-z_][\w.]*)\s*(?:\((.*)\)\s*)?$", value, re.DOTALL)
    if not match:
        return "", ""
    return match.group(1).split(".")[-1], match.group(2) or ""


def _type_role(type_info: TypeInfo) -> str | None:
    names = set(type_info.annotations)
    if names & CLIENT_TYPE_MARKERS:
        return "client"
    if names & CONTROLLER_MARKERS:
        return "server"
    if "RequestMapping" in names and any(
        set(method.annotations) & set(MAPPING_METHODS) for method in type_info.methods
    ):
        return "server"
    return None


def _class_mapping(
    type_info: TypeInfo,
    constants: dict[str, str],
    properties: dict[str, str],
) -> Mapping:
    for name in ("RequestMapping", "HttpExchange", "FeignClient"):
        if name not in type_info.annotations:
            continue
        args = parse_annotation_args(type_info.annotations[name], constants)
        if name == "FeignClient":
            paths = _string_values(args, "path") or [""]
            return Mapping(
                paths=_resolve_all(paths, properties), methods=["ANY"], line=type_info.line
            )
        paths = _string_values(args, "path", "value", "url") or [""]
        methods = _method_values(args, type_info.annotations[name]) or (
            ["ANY"] if name != "HttpExchange" else [MAPPING_METHODS.get(name, "ANY")]
        )
        if name == "HttpExchange":
            methods = _method_values(args, type_info.annotations[name]) or ["ANY"]
        return Mapping(
            paths=_resolve_all(paths, properties),
            methods=methods,
            line=type_info.line,
        )
    return Mapping(paths=[""], methods=["ANY"], line=type_info.line)


def _client_base_url(
    type_info: TypeInfo,
    constants: dict[str, str],
    properties: dict[str, str],
) -> str:
    raw = type_info.annotations.get("FeignClient")
    if raw is None:
        return ""
    args = parse_annotation_args(raw, constants)
    urls = _string_values(args, "url")
    if not urls:
        return ""
    return resolve_placeholders(urls[0], properties)


def _method_mapping(
    method: MethodInfo,
    constants: dict[str, str],
    properties: dict[str, str],
    class_methods: list[str],
) -> Mapping | None:
    for name, raw_args in method.annotations.items():
        if name not in MAPPING_METHODS:
            continue
        args = parse_annotation_args(raw_args, constants)
        paths = _string_values(args, "path", "value", "url") or [""]
        methods = _method_values(args, raw_args)
        if not methods:
            default = MAPPING_METHODS[name]
            methods = class_methods if default == "ANY" and class_methods != ["ANY"] else [default]
        return Mapping(paths=_resolve_all(paths, properties), methods=methods, line=method.line)
    return None


def parse_annotation_args(args: str, constants: dict[str, str] | None = None) -> AnnArgs:
    parser = _ArgParser(args, constants or {})
    return parser.parse()


class _ArgParser:
    def __init__(self, text: str, constants: dict[str, str]) -> None:
        self.text = text
        self.i = 0
        self.constants = constants

    def parse(self) -> AnnArgs:
        result = AnnArgs()
        self._skip()
        while self.i < len(self.text):
            name = self._peek_name()
            if name and self._lookahead_equals(len(name)):
                self.i += len(name)
                self._skip()
                self.i += 1  # '='
                result.named[name] = self._parse_value()
            else:
                result.positional.append(self._parse_value())
            self._skip()
            if self.i < len(self.text) and self.text[self.i] == ",":
                self.i += 1
                self._skip()
                continue
            break
        return result

    def _parse_value(self) -> str | list[str]:
        self._skip()
        if self.i >= len(self.text):
            return ""
        char = self.text[self.i]
        if char in "{[":
            return self._parse_array("}" if char == "{" else "]")
        if char in {'"', "'"}:
            return self._parse_string()
        return self._parse_atom()

    def _parse_array(self, closer: str) -> list[str]:
        self.i += 1
        values: list[str] = []
        self._skip()
        while self.i < len(self.text) and self.text[self.i] != closer:
            item = self._parse_value()
            if isinstance(item, list):
                values.extend(item)
            elif item:
                values.append(item)
            self._skip()
            if self.i < len(self.text) and self.text[self.i] == ",":
                self.i += 1
                self._skip()
        if self.i < len(self.text) and self.text[self.i] == closer:
            self.i += 1
        return values

    def _parse_string(self) -> str:
        quote = self.text[self.i]
        self.i += 1
        chars: list[str] = []
        escape = False
        while self.i < len(self.text):
            char = self.text[self.i]
            self.i += 1
            if escape:
                chars.append("$" if char == "$" else char)
                escape = False
                continue
            if char == "\\":
                escape = True
                continue
            if char == quote:
                break
            chars.append(char)
        return "".join(chars)

    def _parse_atom(self) -> str:
        start = self.i
        while self.i < len(self.text) and self.text[self.i] not in ",}]":
            self.i += 1
        atom = self.text[start : self.i].strip()
        if atom in self.constants:
            return self.constants[atom]
        if "." in atom:
            simple = atom.split(".")[-1]
            if simple in self.constants:
                return self.constants[simple]
        return atom

    def _peek_name(self) -> str:
        self._skip()
        match = re.match(r"[A-Za-z_][\w]*", self.text[self.i :])
        return match.group(0) if match else ""

    def _lookahead_equals(self, name_len: int) -> bool:
        index = self.i + name_len
        while index < len(self.text) and self.text[index].isspace():
            index += 1
        return index < len(self.text) and self.text[index] == "="

    def _skip(self) -> None:
        while self.i < len(self.text) and self.text[self.i].isspace():
            self.i += 1


def _string_values(args: AnnArgs, *keys: str) -> list[str]:
    for key in keys:
        if key in args.named:
            return _as_strings(args.named[key])
    if args.positional and keys and keys[0] in {"path", "value", "url"}:
        # Positional mapping values are paths; skip method-like atoms.
        values = _as_strings(args.positional[0])
        if values and not all(_looks_like_http_method(item) for item in values):
            return values
    return []


def _as_strings(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return [item for item in value if item]
    return [value] if value else []


def _method_values(args: AnnArgs, raw: str) -> list[str]:
    if "method" in args.named:
        tokens = _as_strings(args.named["method"])
        methods = [_http_method_token(token) for token in tokens]
        return [method for method in methods if method]
    found = [_http_method_token(match.group(0)) for match in HTTP_METHOD_TOKEN.finditer(raw)]
    return [method for method in found if method]


def _http_method_token(token: str) -> str:
    match = HTTP_METHOD_TOKEN.search(token)
    if not match:
        return ""
    return match.group(1) or match.group(2) or ""


def _looks_like_http_method(value: str) -> bool:
    return bool(_http_method_token(value)) and "/" not in value


def _resolve_all(paths: list[str], properties: dict[str, str]) -> list[str]:
    resolved = [resolve_placeholders(path, properties) for path in paths]
    return resolved or [""]


def _join_client_url(base: str, path: str) -> str:
    if not base:
        return path or "/"
    if not path or path == "/":
        return base
    if "://" in base:
        return base.rstrip("/") + "/" + path.lstrip("/")
    return join_http_paths(base, path)


def _extract_functional_routes(
    ctx: FileContext,
    result: Extraction,
    constants: dict[str, str],
    properties: dict[str, str],
    context_path: str,
) -> None:
    source = ctx.source
    if "RouterFunction" not in source and "RouterFunctions" not in source:
        return
    grammar_name = "kotlin" if ctx.language == "kotlin" else "java"
    grammar = get_grammar(grammar_name)
    routes: list[tuple[str, str, int]] = []
    if grammar is not None:
        tree = parse_source(grammar, ctx.source_bytes)
        _walk_routes(tree.root_node, ctx.source_bytes, constants, "", routes)
    if not routes:
        routes = _functional_routes_regex(source, constants)
    for method, path, line in routes:
        full = resolve_placeholders(path, properties)
        if context_path:
            full = join_http_paths(context_path, full)
        add_endpoint(result, ctx, method, full, line, "spring-webflux")


def _walk_routes(
    node: object,
    source: bytes,
    constants: dict[str, str],
    prefix: str,
    routes: list[tuple[str, str, int]],
) -> None:
    kind = node.type  # type: ignore[attr-defined]
    if kind in {"method_invocation", "call_expression"}:
        name, args_node, receiver = _invocation_parts(node, source)
        path_prefix = prefix
        if name == "path":
            path_value = _first_string_arg(args_node, source, constants)
            if path_value:
                path_prefix = join_http_paths(prefix, path_value)
                if receiver is not None:
                    _walk_routes(receiver, source, constants, prefix, routes)
                if args_node is not None:
                    for child in args_node.children:
                        _walk_routes(child, source, constants, path_prefix, routes)
                return
        verb = name.upper() if name.upper() in ROUTE_VERBS else ""
        if verb:
            path_value = _first_string_arg(args_node, source, constants)
            if path_value:
                routes.append((verb, join_http_paths(prefix, path_value), start_line(node)))  # type: ignore[arg-type]
        if receiver is not None:
            _walk_routes(receiver, source, constants, prefix, routes)
        if args_node is not None:
            for child in args_node.children:
                _walk_routes(child, source, constants, prefix, routes)
        return
    for child in node.children:  # type: ignore[attr-defined]
        _walk_routes(child, source, constants, prefix, routes)


def _functional_routes_regex(
    source: str,
    constants: dict[str, str],
) -> list[tuple[str, str, int]]:
    routes: list[tuple[str, str, int]] = []
    prefixes = [
        (match.start(), match.group(1))
        for match in re.finditer(r"""\.path\(\s*[\"']([^\"']+)[\"']""", source)
    ]
    pattern = re.compile(
        r"""(?:\.|\b)(?P<verb>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\(\s*(?P<arg>[^,\)]+)"""
    )
    for match in pattern.finditer(source):
        path = _eval_string_expr(match.group("arg"), constants)
        if not path:
            continue
        prefix = ""
        for start, registered in prefixes:
            if start < match.start():
                prefix = registered
        routes.append(
            (
                match.group("verb"),
                join_http_paths(prefix, path) if prefix else path,
                line_of(source, match.start()),
            )
        )
    return routes


def _extract_http_clients(
    ctx: FileContext,
    result: Extraction,
    constants: dict[str, str],
    properties: dict[str, str],
    emitted: set[tuple[int, str, str]],
) -> None:
    source = ctx.source
    if not any(
        token in source
        for token in (
            "RestTemplate",
            "restTemplate",
            "WebClient",
            "webClient",
            "RestClient",
            "restClient",
        )
    ):
        return
    grammar_name = "kotlin" if ctx.language == "kotlin" else "java"
    grammar = get_grammar(grammar_name)
    calls: list[tuple[str, str, int, str]] = []
    if grammar is not None:
        tree = parse_source(grammar, ctx.source_bytes)
        for node in walk(tree.root_node):
            if node.type not in {"method_invocation", "call_expression"}:
                continue
            extracted = _client_call_from_invocation(node, ctx.source_bytes, constants)
            if extracted:
                calls.append(extracted)
    if not calls:
        calls = _client_calls_regex(source, constants)
    for method, url, line, client in calls:
        resolved = resolve_placeholders(url, properties)
        key = (line, method, resolved)
        if key in emitted:
            continue
        emitted.add(key)
        add_client_call(result, ctx, method, resolved, line, client)


def _client_call_from_invocation(
    node: object,
    source: bytes,
    constants: dict[str, str],
) -> tuple[str, str, int, str] | None:
    name, args_node, receiver = _invocation_parts(node, source)
    chain = _invocation_chain(node, source)
    joined = ".".join(chain).lower()
    line = start_line(node)  # type: ignore[arg-type]
    if name.lower() in REST_TEMPLATE_VERBS and (
        "resttemplate" in joined
        or (receiver is not None and "resttemplate" in node_text(receiver, source).lower())  # type: ignore[arg-type]
    ):
        url = _first_string_arg(args_node, source, constants)
        if not url:
            return None
        method = REST_TEMPLATE_VERBS[name.lower()]
        if name.lower() in {"exchange", "execute"}:
            method = _http_method_from_args(args_node, source) or method
        return method, url, line, "spring-http"
    if name == "uri" and any(token in joined for token in ("webclient", "restclient")):
        url = _first_string_arg(args_node, source, constants)
        if not url:
            return None
        method = _fluent_method(receiver, source) or "GET"
        client = "spring-webclient" if "webclient" in joined else "spring-restclient"
        return method, url, line, client
    return None


def _invocation_parts(
    node: object,
    source: bytes,
) -> tuple[str, object | None, object | None]:
    kind = node.type  # type: ignore[attr-defined]
    if kind == "method_invocation":
        name = node_text(child_by_field(node, "name"), source)  # type: ignore[arg-type]
        args = child_by_field(node, "arguments")  # type: ignore[arg-type]
        receiver = child_by_field(node, "object")  # type: ignore[arg-type]
        return name, args, receiver
    # Kotlin call_expression: receiver is typically a navigation_expression.
    children = list(node.children)  # type: ignore[attr-defined]
    args = next((child for child in children if child.type == "value_arguments"), None)
    callee = children[0] if children else None
    name = ""
    receiver = None
    if callee is not None and callee.type == "navigation_expression":
        identifiers = [
            child for child in callee.children if child.type in {"identifier", "simple_identifier"}
        ]
        if identifiers:
            name = node_text(identifiers[-1], source)
        receiver = callee
    elif callee is not None:
        name = node_text(callee, source)
    return name, args, receiver


def _invocation_chain(node: object, source: bytes) -> list[str]:
    names: list[str] = []
    current: object | None = node
    while current is not None:
        name, _args, receiver = _invocation_parts(current, source)
        if name:
            names.append(name)
        if receiver is None:
            break
        if receiver.type in {"method_invocation", "call_expression"}:  # type: ignore[attr-defined]
            current = receiver
            continue
        text = node_text(receiver, source)  # type: ignore[arg-type]
        names.append(text)
        break
    names.reverse()
    return names


def _first_string_arg(
    args_node: object | None,
    source: bytes,
    constants: dict[str, str],
) -> str | None:
    if args_node is None:
        return None
    for child in args_node.children:  # type: ignore[attr-defined]
        if not child.is_named:
            continue
        value = _eval_string_node(child, source, constants)
        if value:
            return value
        # Kotlin value_argument wraps the expression.
        for inner in child.children:
            value = _eval_string_node(inner, source, constants)
            if value:
                return value
        text = node_text(child, source).strip()
        evaluated = _eval_string_expr(text, constants)
        if evaluated:
            return evaluated
    return None


def _http_method_from_args(args_node: object | None, source: bytes) -> str:
    if args_node is None:
        return ""
    return _http_method_token(node_text(args_node, source))  # type: ignore[arg-type]


def _fluent_method(receiver: object | None, source: bytes) -> str:
    current = receiver
    while current is not None:
        if current.type not in {"method_invocation", "call_expression", "navigation_expression"}:  # type: ignore[attr-defined]
            break
        name, args, next_receiver = _invocation_parts(
            current if current.type != "navigation_expression" else current,  # type: ignore[attr-defined]
            source,
        )
        if current.type == "navigation_expression":  # type: ignore[attr-defined]
            text = node_text(current, source)  # type: ignore[arg-type]
            match = re.search(r"\.([A-Za-z_][\w]*)\s*$", text)
            name = match.group(1) if match else name
        lowered = name.lower()
        if lowered == "method":
            return _http_method_from_args(args, source) or "GET"
        if lowered in FLUENT_VERBS and lowered != "method":
            return FLUENT_VERBS[lowered]
        current = next_receiver
        if current is not None and current.type == "navigation_expression":  # type: ignore[attr-defined]
            # Keep walking Kotlin chains encoded as navigation text.
            text = node_text(current, source)  # type: ignore[arg-type]
            for verb, method in FLUENT_VERBS.items():
                if re.search(rf"\.{verb}\s*\(", text):
                    if verb == "method":
                        return _http_method_token(text) or "GET"
                    return method
            break
    return ""


def _eval_string_expr(expr: str, constants: dict[str, str]) -> str | None:
    value = expr.strip()
    quoted = _unquote(value)
    if quoted is not None:
        return quoted
    if value in constants:
        return constants[value]
    if "+" in value:
        parts = [_eval_string_expr(part, constants) for part in value.split("+")]
        if all(part is not None for part in parts):
            return "".join(part or "" for part in parts)
    return None


def _client_calls_regex(
    source: str,
    constants: dict[str, str],
) -> list[tuple[str, str, int, str]]:
    calls: list[tuple[str, str, int, str]] = []
    template = re.compile(
        r"""(?:restTemplate|RestTemplate)\s*\.\s*(?P<verb>getForObject|getForEntity|postForObject|postForEntity|patchForObject|put|delete|exchange|execute)\s*\(\s*(?P<arg>[^,]+)(?P<rest>[^;]*)""",
        re.IGNORECASE,
    )
    for match in template.finditer(source):
        url = _eval_string_expr(match.group("arg"), constants)
        if not url:
            continue
        verb = match.group("verb").lower()
        method = REST_TEMPLATE_VERBS.get(verb, "GET")
        if verb in {"exchange", "execute"}:
            method = _http_method_token(match.group("rest")) or method
        calls.append((method, url, line_of(source, match.start()), "spring-http"))
    fluent = re.compile(
        r"""(?P<client>webClient|WebClient|restClient|RestClient)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options|method)\s*\((?P<vargs>[^)]*)\)\s*\.\s*uri\s*\(\s*(?P<arg>[^,)]+)""",
        re.IGNORECASE,
    )
    for match in fluent.finditer(source):
        url = _eval_string_expr(match.group("arg"), constants)
        if not url:
            continue
        verb = match.group("verb").lower()
        method = FLUENT_VERBS.get(verb, "GET")
        if verb == "method":
            method = _http_method_token(match.group("vargs")) or "GET"
        client = (
            "spring-webclient"
            if "webclient" in match.group("client").lower()
            else "spring-restclient"
        )
        calls.append((method, url, line_of(source, match.start()), client))
    return calls
