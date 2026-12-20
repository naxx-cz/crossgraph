"""Language plugin registry and tree-sitter symbol extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.treesitter import (
    child_by_field,
    collect_type_names,
    enclosing_of_types,
    end_line,
    get_grammar,
    identifier_name,
    node_text,
    parse_source,
    start_line,
    walk,
)
from crossgraph.ids import file_id, symbol_id
from crossgraph.models import Edge, EdgeKind, Node, NodeKind, SymbolKind

EXTENSION_LANGUAGE = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".go": "go",
    ".cs": "csharp",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".proto": "proto",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".graphqls": "graphql",
    ".bpmn": "bpmn",
    ".dmn": "dmn",
}


@dataclass(frozen=True, slots=True)
class LanguagePlugin:
    name: str
    grammar_name: str
    class_types: frozenset[str]
    interface_types: frozenset[str]
    function_types: frozenset[str]
    method_types: frozenset[str]
    import_types: frozenset[str]
    call_types: frozenset[str]
    container_types: frozenset[str]


PLUGINS: dict[str, LanguagePlugin] = {
    "python": LanguagePlugin(
        name="python",
        grammar_name="python",
        class_types=frozenset({"class_definition"}),
        interface_types=frozenset(),
        function_types=frozenset({"function_definition"}),
        method_types=frozenset({"function_definition"}),
        import_types=frozenset({"import_statement", "import_from_statement"}),
        call_types=frozenset({"call"}),
        container_types=frozenset({"class_definition"}),
    ),
    "javascript": LanguagePlugin(
        name="javascript",
        grammar_name="javascript",
        class_types=frozenset({"class_declaration", "class"}),
        interface_types=frozenset(),
        function_types=frozenset({"function_declaration", "generator_function_declaration"}),
        method_types=frozenset({"method_definition"}),
        import_types=frozenset({"import_statement"}),
        call_types=frozenset({"call_expression"}),
        container_types=frozenset({"class_declaration", "class"}),
    ),
    "typescript": LanguagePlugin(
        name="typescript",
        grammar_name="typescript",
        class_types=frozenset({"class_declaration", "class"}),
        interface_types=frozenset({"interface_declaration"}),
        function_types=frozenset({"function_declaration", "generator_function_declaration"}),
        method_types=frozenset({"method_definition"}),
        import_types=frozenset({"import_statement"}),
        call_types=frozenset({"call_expression"}),
        container_types=frozenset({"class_declaration", "class", "interface_declaration"}),
    ),
    "tsx": LanguagePlugin(
        name="tsx",
        grammar_name="tsx",
        class_types=frozenset({"class_declaration", "class"}),
        interface_types=frozenset({"interface_declaration"}),
        function_types=frozenset({"function_declaration", "generator_function_declaration"}),
        method_types=frozenset({"method_definition"}),
        import_types=frozenset({"import_statement"}),
        call_types=frozenset({"call_expression"}),
        container_types=frozenset({"class_declaration", "class", "interface_declaration"}),
    ),
    "java": LanguagePlugin(
        name="java",
        grammar_name="java",
        class_types=frozenset({"class_declaration", "enum_declaration", "record_declaration"}),
        interface_types=frozenset({"interface_declaration"}),
        function_types=frozenset(),
        method_types=frozenset({"method_declaration", "constructor_declaration"}),
        import_types=frozenset({"import_declaration"}),
        call_types=frozenset({"method_invocation"}),
        container_types=frozenset(
            {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}
        ),
    ),
    "go": LanguagePlugin(
        name="go",
        grammar_name="go",
        class_types=frozenset({"type_spec"}),
        interface_types=frozenset({"type_spec"}),
        function_types=frozenset({"function_declaration"}),
        method_types=frozenset({"method_declaration"}),
        import_types=frozenset({"import_declaration", "import_spec"}),
        call_types=frozenset({"call_expression"}),
        container_types=frozenset({"type_spec"}),
    ),
    "csharp": LanguagePlugin(
        name="csharp",
        grammar_name="csharp",
        class_types=frozenset({"class_declaration", "record_declaration", "struct_declaration"}),
        interface_types=frozenset({"interface_declaration"}),
        function_types=frozenset(),
        method_types=frozenset({"method_declaration", "constructor_declaration"}),
        import_types=frozenset({"using_directive"}),
        call_types=frozenset({"invocation_expression"}),
        container_types=frozenset(
            {"class_declaration", "interface_declaration", "record_declaration", "struct_declaration"}
        ),
    ),
    "kotlin": LanguagePlugin(
        name="kotlin",
        grammar_name="kotlin",
        class_types=frozenset({"class_declaration"}),
        interface_types=frozenset({"class_declaration"}),
        function_types=frozenset({"function_declaration"}),
        method_types=frozenset({"function_declaration"}),
        import_types=frozenset({"import"}),
        call_types=frozenset({"call_expression"}),
        container_types=frozenset({"class_declaration"}),
    ),
}


def language_for_path(path: str) -> str | None:
    lower = path.lower()
    for ext, language in EXTENSION_LANGUAGE.items():
        if lower.endswith(ext):
            return language
    return None


def get_plugin(language: str) -> LanguagePlugin | None:
    return PLUGINS.get(language)


def extract_language(ctx: FileContext) -> Extraction:
    result = Extraction()
    if not ctx.language:
        return result
    plugin = get_plugin(ctx.language)
    if plugin is None:
        return result
    grammar = get_grammar(plugin.grammar_name)
    if grammar is None:
        if ctx.language == "csharp":
            _csharp_regex_fallback(ctx, result, file_id(ctx.repo, ctx.relative_path))
        return result

    tree = parse_source(grammar, ctx.source_bytes)
    file_node_id = file_id(ctx.repo, ctx.relative_path)
    symbols_by_node: dict[int, Node] = {}
    container_qnames: dict[int, str] = {}

    for node in walk(tree.root_node):
        symbol = _symbol_from_node(plugin, ctx, node, container_qnames)
        if symbol is None:
            continue
        result.nodes.append(symbol)
        symbols_by_node[node.id] = symbol
        container_qnames[node.id] = symbol.qualified_name
        result.edges.append(Edge(src=file_node_id, dst=symbol.id, kind=EdgeKind.DEFINES))
        parent_container = enclosing_of_types(node, set(plugin.container_types))
        if parent_container is not None and parent_container.id in symbols_by_node:
            parent_symbol = symbols_by_node[parent_container.id]
            result.edges.append(Edge(src=parent_symbol.id, dst=symbol.id, kind=EdgeKind.CONTAINS))

        if symbol.symbol_kind in {SymbolKind.CLASS, SymbolKind.INTERFACE}:
            for base in _bases(plugin, node, ctx.source_bytes):
                target = _find_symbol_id(result.nodes, ctx.repo, base)
                if target:
                    result.edges.append(Edge(src=symbol.id, dst=target, kind=EdgeKind.INHERITS))
                else:
                    # Keep a lightweight unresolved marker in extra for later matching.
                    symbol.extra.setdefault("bases", []).append(base)

    for node in walk(tree.root_node):
        if node.type in plugin.import_types:
            imported = _import_name(plugin, node, ctx.source_bytes)
            if imported:
                result.edges.append(
                    Edge(
                        src=file_node_id,
                        dst=file_node_id,
                        kind=EdgeKind.IMPORTS,
                        extra={"import": imported, "unresolved": True},
                    )
                )
        if node.type in plugin.call_types:
            callee = _call_name(plugin, node, ctx.source_bytes)
            if not callee:
                continue
            caller = _enclosing_symbol(node, symbols_by_node, plugin)
            src = caller.id if caller else file_node_id
            target = _find_callable_id(result.nodes, callee)
            if target and target != src:
                result.edges.append(
                    Edge(src=src, dst=target, kind=EdgeKind.CALLS, extra={"callee": callee})
                )
            else:
                result.edges.append(
                    Edge(
                        src=src,
                        dst=src,
                        kind=EdgeKind.CALLS,
                        extra={"callee": callee, "unresolved": True},
                    )
                )
    if ctx.language == "kotlin":
        _kotlin_regex_fallback(ctx, result, file_node_id)
    return result


_KOTLIN_TYPE = re.compile(r"\b(?P<kind>class|interface|object)\s+(?P<name>[A-Za-z_][\w]*)")
_KOTLIN_FUN = re.compile(r"\bfun\s+(?P<name>[A-Za-z_][\w]*)\s*\(")
_CSHARP_TYPE = re.compile(
    r"\b(?P<kind>class|interface|record|struct)\s+(?P<name>[A-Za-z_][\w]*)"
)
_CSHARP_METHOD = re.compile(
    r"(?:public|private|protected|internal|static|async|override|virtual|sealed|\s)+"
    r"(?:[\w.<>,\[\]?]+\s+)+(?P<name>[A-Za-z_][\w]*)\s*\("
)


def _kotlin_regex_fallback(ctx: FileContext, result: Extraction, file_node_id: str) -> None:
    """Recover Kotlin symbols when annotated declarations confuse the grammar."""
    existing = {(node.name, node.symbol_kind) for node in result.nodes if node.kind == NodeKind.SYMBOL}
    current_type: str | None = None
    for line_no, line in enumerate(ctx.source.splitlines(), start=1):
        type_match = _KOTLIN_TYPE.search(line)
        if type_match:
            name = type_match.group("name")
            kind = (
                SymbolKind.INTERFACE
                if type_match.group("kind") == "interface"
                else SymbolKind.CLASS
            )
            current_type = name
            if (name, str(kind)) in existing or (name, kind) in existing:
                continue
            node = Node(
                id=symbol_id(ctx.repo, ctx.relative_path, name, str(kind)),
                kind=NodeKind.SYMBOL,
                name=name,
                qualified_name=name,
                repo=ctx.repo,
                path=ctx.relative_path,
                language=ctx.language,
                symbol_kind=str(kind),
                start_line=line_no,
                end_line=line_no,
            )
            result.nodes.append(node)
            result.edges.append(Edge(src=file_node_id, dst=node.id, kind=EdgeKind.DEFINES))
            existing.add((name, str(kind)))
            continue
        fun_match = _KOTLIN_FUN.search(line)
        if not fun_match:
            continue
        name = fun_match.group("name")
        kind = SymbolKind.METHOD if current_type and line.startswith((" ", "\t")) else SymbolKind.FUNCTION
        qualified = f"{current_type}.{name}" if kind == SymbolKind.METHOD and current_type else name
        if (name, str(kind)) in existing:
            continue
        # Replace a misclassified top-level function with a method when needed.
        result.nodes = [
            node
            for node in result.nodes
            if not (
                node.kind == NodeKind.SYMBOL
                and node.name == name
                and node.symbol_kind == SymbolKind.FUNCTION
                and kind == SymbolKind.METHOD
            )
        ]
        node = Node(
            id=symbol_id(ctx.repo, ctx.relative_path, qualified, str(kind)),
            kind=NodeKind.SYMBOL,
            name=name,
            qualified_name=qualified,
            repo=ctx.repo,
            path=ctx.relative_path,
            language=ctx.language,
            symbol_kind=str(kind),
            start_line=line_no,
            end_line=line_no,
        )
        result.nodes.append(node)
        result.edges.append(Edge(src=file_node_id, dst=node.id, kind=EdgeKind.DEFINES))
        existing.add((name, str(kind)))
        if line.strip() == "}":
            current_type = None
    # Close type scope on a lone closing brace.
    return


def _csharp_regex_fallback(ctx: FileContext, result: Extraction, file_node_id: str) -> None:
    """Recover C# symbols when the optional tree-sitter grammar is unavailable."""
    existing = {(node.name, node.symbol_kind) for node in result.nodes if node.kind == NodeKind.SYMBOL}
    current_type: str | None = None
    for line_no, line in enumerate(ctx.source.splitlines(), start=1):
        type_match = _CSHARP_TYPE.search(line)
        if type_match:
            name = type_match.group("name")
            kind = (
                SymbolKind.INTERFACE
                if type_match.group("kind") == "interface"
                else SymbolKind.CLASS
            )
            current_type = name
            if (name, str(kind)) in existing or (name, kind) in existing:
                continue
            node = Node(
                id=symbol_id(ctx.repo, ctx.relative_path, name, str(kind)),
                kind=NodeKind.SYMBOL,
                name=name,
                qualified_name=name,
                repo=ctx.repo,
                path=ctx.relative_path,
                language=ctx.language,
                symbol_kind=str(kind),
                start_line=line_no,
                end_line=line_no,
            )
            result.nodes.append(node)
            result.edges.append(Edge(src=file_node_id, dst=node.id, kind=EdgeKind.DEFINES))
            existing.add((name, str(kind)))
            continue
        method_match = _CSHARP_METHOD.search(line)
        if not method_match or current_type is None:
            if line.strip() == "}":
                current_type = None
            continue
        name = method_match.group("name")
        if name in {"if", "for", "while", "switch", "catch", "using", "return", "class"}:
            continue
        qualified = f"{current_type}.{name}"
        if (name, str(SymbolKind.METHOD)) in existing:
            continue
        node = Node(
            id=symbol_id(ctx.repo, ctx.relative_path, qualified, str(SymbolKind.METHOD)),
            kind=NodeKind.SYMBOL,
            name=name,
            qualified_name=qualified,
            repo=ctx.repo,
            path=ctx.relative_path,
            language=ctx.language,
            symbol_kind=str(SymbolKind.METHOD),
            start_line=line_no,
            end_line=line_no,
        )
        result.nodes.append(node)
        result.edges.append(Edge(src=file_node_id, dst=node.id, kind=EdgeKind.DEFINES))
        existing.add((name, str(SymbolKind.METHOD)))
        if line.strip() == "}":
            current_type = None


def _symbol_from_node(
    plugin: LanguagePlugin,
    ctx: FileContext,
    node: object,
    container_qnames: dict[int, str],
) -> Node | None:
    from tree_sitter import Node as TSNode

    assert isinstance(node, TSNode)
    kind = _classify(plugin, node, ctx.source_bytes)
    if kind is None:
        return None
    name = identifier_name(node, ctx.source_bytes)
    if plugin.name == "go" and node.type == "type_spec":
        type_node = child_by_field(node, "type")
        if type_node is None or type_node.type not in {"struct_type", "interface_type"}:
            return None
        kind = SymbolKind.INTERFACE if type_node.type == "interface_type" else SymbolKind.CLASS
    if not name:
        return None
    parent = enclosing_of_types(node, set(plugin.container_types))
    if parent is not None and parent.id in container_qnames:
        qualified = f"{container_qnames[parent.id]}.{name}"
        if kind == SymbolKind.FUNCTION:
            kind = SymbolKind.METHOD
    else:
        qualified = name
        if plugin.name == "go" and node.type == "method_declaration":
            receiver = _go_receiver_type(node, ctx.source_bytes)
            if receiver:
                qualified = f"{receiver}.{name}"
                kind = SymbolKind.METHOD
    return Node(
        id=symbol_id(ctx.repo, ctx.relative_path, qualified, str(kind)),
        kind=NodeKind.SYMBOL,
        name=name,
        qualified_name=qualified,
        repo=ctx.repo,
        path=ctx.relative_path,
        language=ctx.language,
        symbol_kind=str(kind),
        start_line=start_line(node),
        end_line=end_line(node),
    )


def _classify(plugin: LanguagePlugin, node: object, source: bytes) -> SymbolKind | None:
    from tree_sitter import Node as TSNode

    assert isinstance(node, TSNode)
    if plugin.name == "kotlin" and node.type == "class_declaration":
        if any(child.type == "interface" for child in node.children):
            return SymbolKind.INTERFACE
        return SymbolKind.CLASS
    if plugin.name == "go" and node.type == "type_spec":
        return SymbolKind.CLASS
    if node.type in plugin.interface_types and node.type not in plugin.class_types:
        return SymbolKind.INTERFACE
    if node.type in plugin.class_types:
        return SymbolKind.CLASS
    if node.type in plugin.method_types:
        parent = enclosing_of_types(node, set(plugin.container_types))
        if parent is not None or plugin.name in {"java", "csharp", "go"}:
            return SymbolKind.METHOD
        if node.type in plugin.function_types:
            return SymbolKind.FUNCTION
        return SymbolKind.METHOD
    if node.type in plugin.function_types:
        return SymbolKind.FUNCTION
    return None


def _bases(plugin: LanguagePlugin, node: object, source: bytes) -> list[str]:
    from tree_sitter import Node as TSNode

    assert isinstance(node, TSNode)
    if plugin.name == "python":
        return collect_type_names(child_by_field(node, "superclasses"), source)
    if plugin.name == "java":
        names = collect_type_names(child_by_field(node, "superclass"), source)
        names.extend(collect_type_names(child_by_field(node, "interfaces"), source))
        for child in node.children:
            if child.type == "extends_interfaces":
                names.extend(collect_type_names(child, source))
        return names
    if plugin.name in {"javascript", "typescript", "tsx"}:
        heritage = next((child for child in node.children if child.type == "class_heritage"), None)
        return collect_type_names(heritage, source)
    if plugin.name == "csharp":
        base_list = next((child for child in node.children if child.type == "base_list"), None)
        return collect_type_names(base_list, source)
    if plugin.name == "kotlin":
        specs = next((child for child in node.children if child.type == "delegation_specifiers"), None)
        return collect_type_names(specs, source)
    return []


def _import_name(plugin: LanguagePlugin, node: object, source: bytes) -> str:
    from tree_sitter import Node as TSNode

    assert isinstance(node, TSNode)
    text = node_text(node, source).strip()
    return " ".join(text.split())


def _call_name(plugin: LanguagePlugin, node: object, source: bytes) -> str:
    from tree_sitter import Node as TSNode

    assert isinstance(node, TSNode)
    if plugin.name == "python":
        return node_text(child_by_field(node, "function"), source)
    if plugin.name == "java":
        obj = node_text(child_by_field(node, "object"), source)
        name = node_text(child_by_field(node, "name"), source)
        return f"{obj}.{name}" if obj and name else name
    function = child_by_field(node, "function")
    if function is not None:
        return node_text(function, source)
    if node.children:
        return node_text(node.children[0], source)
    return ""


def _enclosing_symbol(node: object, symbols_by_node: dict[int, Node], plugin: LanguagePlugin) -> Node | None:
    from tree_sitter import Node as TSNode

    assert isinstance(node, TSNode)
    current = node.parent
    callable_types = set(plugin.function_types) | set(plugin.method_types)
    while current is not None:
        if current.id in symbols_by_node and current.type in callable_types:
            return symbols_by_node[current.id]
        current = current.parent
    return None


def _find_symbol_id(nodes: list[Node], repo: str, name: str) -> str | None:
    simple = name.split(".")[-1]
    for node in nodes:
        if node.kind == NodeKind.SYMBOL and node.repo == repo and node.name == simple:
            return node.id
    return None


def _find_callable_id(nodes: list[Node], callee: str) -> str | None:
    simple = callee.split(".")[-1]
    matches = [
        node
        for node in nodes
        if node.kind == NodeKind.SYMBOL
        and node.symbol_kind in {SymbolKind.FUNCTION, SymbolKind.METHOD}
        and node.name == simple
    ]
    if len(matches) == 1:
        return matches[0].id
    return None


def _go_receiver_type(node: object, source: bytes) -> str:
    from tree_sitter import Node as TSNode

    assert isinstance(node, TSNode)
    receiver = child_by_field(node, "receiver")
    if receiver is None:
        return ""
    names = collect_type_names(receiver, source)
    return names[-1] if names else ""
