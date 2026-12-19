"""GraphQL backend resolvers and frontend/client operation extractors."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.jvm.annotations import iter_annotations
from crossgraph.extract.rpc.emit import add_graphql_edge, normalize_operation_type
from crossgraph.extract.rpc.graphql_schema import extract_graphql_operations, top_level_fields
from crossgraph.extract.rpc.textutil import (
    line_of,
    matching_brace,
    strip_c_comments,
    strip_hash_comments,
)
from crossgraph.models import EdgeKind

GRAPHQL_HINT = re.compile(
    r"graphql|GraphQL|gql`|graphql`|@QueryMapping|@MutationMapping|@SubscriptionMapping|"
    r"@SchemaMapping|@GraphQLApi|@DgsQuery|@DgsMutation|@DgsData|@nestjs/graphql|"
    r"@Resolver|strawberry|ariadne|graphene|useQuery|useMutation|useLazyQuery|"
    r"useSubscription|Query\s*:\s*\{|Mutation\s*:\s*\{",
)

SPRING_MAPPING = {
    "QueryMapping": "Query",
    "MutationMapping": "Mutation",
    "SubscriptionMapping": "Subscription",
}
NEXT_CALLABLE = re.compile(
    r"(?:(?:public|protected|private|internal|override|suspend|async|open|fun|def)\s+)*"
    r"(?:[\w.<>,\[\]?]+\s+)*"
    r"(?P<name>\w+)\s*\(",
)
SKIP_METHOD_NAMES = {
    "class",
    "fun",
    "def",
    "public",
    "void",
    "override",
    "if",
    "for",
    "while",
    "switch",
    "return",
}
NAMED_VALUE = re.compile(
    r"""(?:(?:name|field|value)\s*=\s*)?[\"'](?P<name>[^\"']+)[\"']""",
)
SCHEMA_MAPPING = re.compile(
    r"""typeName\s*=\s*[\"'](?P<type>Query|Mutation|Subscription)[\"']"""
    r"""[\s\S]{0,80}?field\s*=\s*[\"'](?P<field>[^\"']+)[\"']"""
    r"""|field\s*=\s*[\"'](?P<field2>[^\"']+)[\"']"""
    r"""[\s\S]{0,80}?typeName\s*=\s*[\"'](?P<type2>Query|Mutation|Subscription)[\"']""",
)
DGS_DATA = re.compile(
    r"""parentType\s*=\s*[\"'](?P<type>Query|Mutation|Subscription)[\"']"""
    r"""[\s\S]{0,80}?field\s*=\s*[\"'](?P<field>[^\"']+)[\"']"""
    r"""|field\s*=\s*[\"'](?P<field2>[^\"']+)[\"']"""
    r"""[\s\S]{0,80}?parentType\s*=\s*[\"'](?P<type2>Query|Mutation|Subscription)[\"']""",
)
QUARKUS_ANN = {"Query": "Query", "Mutation": "Mutation", "Subscription": "Subscription"}
NEST_ANN = {"Query": "Query", "Mutation": "Mutation", "Subscription": "Subscription"}
RESOLVER_MAP = re.compile(r"\b(?P<type>Query|Mutation|Subscription)\s*:\s*\{")
STRAWBERRY_CLASS = re.compile(
    r"class\s+(?P<name>Query|Mutation|Subscription)\b[\s\S]{0,80}?:",
)
STRAWBERRY_FIELD = re.compile(r"@strawberry\.(?:field|mutation|subscription)\b")
ARIADNE_FIELD = re.compile(
    r"@(?P<obj>query|mutation|subscription)\.field\(\s*[\"'](?P<field>[^\"']+)[\"']",
)
GRAPHENE_RESOLVE = re.compile(r"def\s+resolve_(?P<field>\w+)\s*\(")
GQL_TEMPLATE = re.compile(
    r"(?:gql|graphql)\s*`(?P<body>[\s\S]*?)`",
)
CLIENT_HOOK = re.compile(
    r"\b(?:useQuery|useMutation|useLazyQuery|useSubscription|client\.query|client\.mutate)\s*\(",
)


def extract_graphql_code(ctx: FileContext) -> Extraction:
    result = Extraction()
    language = ctx.language
    if language not in {"java", "kotlin", "python", "javascript", "typescript", "tsx"}:
        return result
    source = ctx.source
    if not GRAPHQL_HINT.search(source):
        return result
    if language in {"java", "kotlin"}:
        _extract_jvm_resolvers(ctx, source, result)
    elif language == "python":
        _extract_python_resolvers(ctx, source, result)
    else:
        cleaned = strip_c_comments(source)
        _extract_js_resolvers(ctx, cleaned, result)
        _extract_js_clients(ctx, source, result)
    return result


def _extract_jvm_resolvers(ctx: FileContext, source: str, result: Extraction) -> None:
    annotations = iter_annotations(source)
    graphql_api = any(name == "GraphQLApi" for name, _args, _start in annotations)
    for name, args, start in annotations:
        operation_type = None
        field = None
        if name in SPRING_MAPPING:
            operation_type = SPRING_MAPPING[name]
            field = _annotation_field(args) or _following_method(source, start)
        elif name == "SchemaMapping":
            mapped = SCHEMA_MAPPING.search(args)
            if mapped:
                operation_type = mapped.group("type") or mapped.group("type2")
                field = mapped.group("field") or mapped.group("field2")
            else:
                field = _following_method(source, start)
                type_match = re.search(r"""typeName\s*=\s*[\"'](\w+)[\"']""", args)
                if type_match and type_match.group(1) in {"Query", "Mutation", "Subscription"}:
                    operation_type = type_match.group(1)
        elif name in {"DgsQuery", "DgsMutation"}:
            operation_type = "Query" if name == "DgsQuery" else "Mutation"
            field = _annotation_field(args) or _following_method(source, start)
        elif name == "DgsData":
            mapped = DGS_DATA.search(args)
            if mapped:
                operation_type = mapped.group("type") or mapped.group("type2")
                field = mapped.group("field") or mapped.group("field2")
        elif graphql_api and name in QUARKUS_ANN:
            operation_type = QUARKUS_ANN[name]
            field = _annotation_field(args) or _following_method(source, start)
        if operation_type and field:
            add_graphql_edge(
                result,
                ctx,
                operation_type,
                field,
                EdgeKind.GRAPHQL_RESOLVES,
                line=line_of(source, start),
                extra={"framework": "jvm-graphql"},
            )


def _extract_js_resolvers(ctx: FileContext, source: str, result: Extraction) -> None:
    nest = "@nestjs/graphql" in ctx.source or "@Resolver" in source or "graphql" in source.lower()
    if nest:
        for name, args, start in iter_annotations(source):
            if name not in NEST_ANN:
                continue
            field = _annotation_field(args) or _following_method(source, start)
            if field:
                add_graphql_edge(
                    result,
                    ctx,
                    NEST_ANN[name],
                    field,
                    EdgeKind.GRAPHQL_RESOLVES,
                    line=line_of(source, start),
                    extra={"framework": "nestjs-graphql"},
                )
    for match in RESOLVER_MAP.finditer(source):
        open_index = match.end() - 1
        close_index = matching_brace(source, open_index)
        if close_index == -1:
            continue
        body = source[open_index + 1 : close_index]
        for field_match in re.finditer(r"(?:^|[,{\s])(?P<field>[_A-Za-z]\w*)\s*:", body):
            field = field_match.group("field")
            if field in {"async", "function"}:
                continue
            add_graphql_edge(
                result,
                ctx,
                match.group("type"),
                field,
                EdgeKind.GRAPHQL_RESOLVES,
                line=line_of(source, match.start()),
                extra={"framework": "apollo"},
            )


def _extract_python_resolvers(ctx: FileContext, source: str, result: Extraction) -> None:
    for match in ARIADNE_FIELD.finditer(source):
        add_graphql_edge(
            result,
            ctx,
            normalize_operation_type(match.group("obj")),
            match.group("field"),
            EdgeKind.GRAPHQL_RESOLVES,
            line=line_of(source, match.start()),
            extra={"framework": "ariadne"},
        )
    for class_match in STRAWBERRY_CLASS.finditer(source):
        operation_type = class_match.group("name")
        body = _python_class_body(source, class_match.end())
        if "strawberry" not in source and "@strawberry" not in body:
            continue
        for field_match in STRAWBERRY_FIELD.finditer(body):
            method = _following_method(body, field_match.start())
            named = re.search(
                r"""@strawberry\.(?:field|mutation)\(\s*(?:name\s*=\s*)?[\"']([^\"']+)[\"']""",
                body[field_match.start() : field_match.start() + 120],
            )
            field = named.group(1) if named else method
            if field:
                add_graphql_edge(
                    result,
                    ctx,
                    operation_type,
                    field,
                    EdgeKind.GRAPHQL_RESOLVES,
                    line=line_of(source, class_match.end() + field_match.start()),
                    extra={"framework": "strawberry"},
                )
    if "graphene" in source:
        class_match = re.search(r"class\s+(Query|Mutation|Subscription)\b", source)
        operation_type = class_match.group(1) if class_match else "Query"
        for match in GRAPHENE_RESOLVE.finditer(source):
            add_graphql_edge(
                result,
                ctx,
                operation_type,
                match.group("field"),
                EdgeKind.GRAPHQL_RESOLVES,
                line=line_of(source, match.start()),
                extra={"framework": "graphene"},
            )


def _extract_js_clients(ctx: FileContext, source: str, result: Extraction) -> None:
    for match in GQL_TEMPLATE.finditer(source):
        extract_graphql_operations(ctx, match.group("body"), result, EdgeKind.GRAPHQL_CALLS)
        # gql bodies may omit the wrapping operation keyword and start with `{`.
        body = strip_hash_comments(match.group("body")).strip()
        if body.startswith("{"):
            close_index = matching_brace(body, 0)
            if close_index != -1:
                for field in top_level_fields(body[1:close_index]):
                    add_graphql_edge(result, ctx, "Query", field, EdgeKind.GRAPHQL_CALLS)
    if CLIENT_HOOK.search(source):
        # Hooks typically consume a nearby gql document already extracted above.
        # Also accept inline operation strings passed to client.query / client.mutate.
        for match in re.finditer(
            r"""(?:query|mutation)\s*:\s*(?:gql|graphql)?\s*[`'"](?P<body>[\s\S]*?)[`'"]""",
            source,
        ):
            extract_graphql_operations(ctx, match.group("body"), result, EdgeKind.GRAPHQL_CALLS)


def _annotation_field(args: str) -> str:
    if not args or not args.strip():
        return ""
    named = re.search(r"""(?:name|field|value)\s*=\s*[\"']([^\"']+)[\"']""", args)
    if named:
        return named.group(1)
    positional = NAMED_VALUE.search(args)
    if positional and "typeName" not in args and "parentType" not in args:
        return positional.group("name")
    return ""


def _following_method(source: str, start: int) -> str:
    window = source[start : start + 280]
    # Skip the annotation itself, including optional argument lists.
    search_from = 0
    annotation = re.match(r"@[\w.]+", window)
    if annotation:
        search_from = annotation.end()
        rest = window[search_from:].lstrip()
        skipped = len(window[search_from:]) - len(rest)
        if rest.startswith("("):
            depth = 0
            for index, char in enumerate(rest):
                if char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0:
                        search_from = search_from + skipped + index + 1
                        break
    match = NEXT_CALLABLE.search(window[search_from:])
    if not match:
        return ""
    name = match.group("name")
    if name in SKIP_METHOD_NAMES:
        nxt = NEXT_CALLABLE.search(window[search_from + match.end() :])
        return nxt.group("name") if nxt else ""
    return name


def _python_class_body(source: str, start: int) -> str:
    lines = source[start:].splitlines(keepends=True)
    body: list[str] = []
    for index, line in enumerate(lines):
        if index == 0:
            body.append(line)
            continue
        if line.strip() and not line.startswith((" ", "\t")):
            break
        body.append(line)
    return "".join(body)
