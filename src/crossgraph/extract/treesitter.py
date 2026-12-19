"""Tree-sitter helpers and optional grammar loading."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from tree_sitter import Language, Node, Parser, Tree


@dataclass(frozen=True, slots=True)
class Grammar:
    name: str
    language: Language


def load_grammar(name: str) -> Grammar | None:
    """Load a tree-sitter grammar, returning None when the package is missing."""
    try:
        language = _LANGUAGE_LOADERS[name]()
    except Exception:
        return None
    return Grammar(name=name, language=language)


def _load_python() -> Language:
    import tree_sitter_python as tspython

    return Language(tspython.language())


def _load_javascript() -> Language:
    import tree_sitter_javascript as tsjavascript

    return Language(tsjavascript.language())


def _load_typescript() -> Language:
    import tree_sitter_typescript as tstypescript

    return Language(tstypescript.language_typescript())


def _load_tsx() -> Language:
    import tree_sitter_typescript as tstypescript

    return Language(tstypescript.language_tsx())


def _load_java() -> Language:
    import tree_sitter_java as tsjava

    return Language(tsjava.language())


def _load_go() -> Language:
    import tree_sitter_go as tsgo

    return Language(tsgo.language())


def _load_csharp() -> Language:
    import tree_sitter_c_sharp as tscsharp

    return Language(tscsharp.language())


def _load_kotlin() -> Language:
    import tree_sitter_kotlin as tskotlin

    return Language(tskotlin.language())


_LANGUAGE_LOADERS: dict[str, Callable[[], Language]] = {
    "python": _load_python,
    "javascript": _load_javascript,
    "typescript": _load_typescript,
    "tsx": _load_tsx,
    "java": _load_java,
    "go": _load_go,
    "csharp": _load_csharp,
    "kotlin": _load_kotlin,
}


_GRAMMAR_CACHE: dict[str, Grammar | None] = {}


def get_grammar(name: str) -> Grammar | None:
    if name not in _GRAMMAR_CACHE:
        _GRAMMAR_CACHE[name] = load_grammar(name)
    return _GRAMMAR_CACHE[name]


def parse_source(grammar: Grammar, source: bytes) -> Tree:
    parser = Parser(grammar.language)
    return parser.parse(source)


def walk(node: Node) -> Iterator[Node]:
    yield node
    for child in node.children:
        yield from walk(child)


def node_text(node: Node | None, source: bytes) -> str:
    if node is None:
        return ""
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def child_by_field(node: Node, field: str) -> Node | None:
    return node.child_by_field_name(field)


def named_children(node: Node) -> list[Node]:
    return [child for child in node.children if child.is_named]


def start_line(node: Node) -> int:
    return node.start_point[0] + 1


def end_line(node: Node) -> int:
    return node.end_point[0] + 1


def enclosing_of_types(node: Node, types: set[str]) -> Node | None:
    current = node.parent
    while current is not None:
        if current.type in types:
            return current
        current = current.parent
    return None


def identifier_name(node: Node, source: bytes) -> str:
    name_node = child_by_field(node, "name")
    if name_node is not None:
        return node_text(name_node, source)
    for child in node.children:
        if child.type in {"identifier", "type_identifier", "property_identifier", "field_identifier"}:
            return node_text(child, source)
    return ""


def collect_type_names(node: Node | None, source: bytes) -> list[str]:
    if node is None:
        return []
    names: list[str] = []
    for child in walk(node):
        if child.type in {"identifier", "type_identifier"} and child.parent is not None:
            text = node_text(child, source)
            if text and text not in {"extends", "implements", "public", "private"}:
                names.append(text)
    # Deduplicate while preserving order.
    seen: set[str] = set()
    ordered: list[str] = []
    for name in names:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def language_available(name: str) -> bool:
    return get_grammar(name) is not None


def available_languages() -> list[str]:
    return [name for name in _LANGUAGE_LOADERS if language_available(name)]


def grammar_status() -> dict[str, bool]:
    return {name: language_available(name) for name in _LANGUAGE_LOADERS}


# Re-export for type checkers / callers that want the raw node type.
TreeNode = Node
AnyNode = Any
