"""Dispatch gRPC and GraphQL extractors by file type."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.rpc.graphql import extract_graphql_code
from crossgraph.extract.rpc.graphql_schema import SCHEMA_SUFFIXES, extract_graphql_schema
from crossgraph.extract.rpc.grpc import extract_grpc_code
from crossgraph.extract.rpc.proto import extract_proto


def extract_rpc(ctx: FileContext) -> Extraction:
    result = Extraction()
    suffix = ctx.path.suffix.lower()
    if suffix == ".proto":
        result.extend(extract_proto(ctx))
        return result
    if suffix in SCHEMA_SUFFIXES:
        result.extend(extract_graphql_schema(ctx))
        return result
    result.extend(extract_grpc_code(ctx))
    result.extend(extract_graphql_code(ctx))
    return result
