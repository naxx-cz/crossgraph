"""Dispatch Python, Go, and .NET backend extractors."""

from __future__ import annotations

from crossgraph.extract.backends.dotnet import extract_dotnet
from crossgraph.extract.backends.go_be import extract_go_backend
from crossgraph.extract.backends.python_be import extract_python_backend
from crossgraph.extract.base import Extraction, FileContext


def extract_backends(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language == "python":
        result.extend(extract_python_backend(ctx))
    elif ctx.language == "go":
        result.extend(extract_go_backend(ctx))
    elif ctx.language == "csharp":
        result.extend(extract_dotnet(ctx))
    return result
