"""Shared extraction types."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from crossgraph.models import Edge, Node


@dataclass(slots=True)
class FileContext:
    repo: str
    repo_root: Path
    path: Path
    relative_path: str
    language: str | None
    source: str
    source_bytes: bytes


@dataclass
class Extraction:
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)

    def extend(self, other: Extraction) -> None:
        self.nodes.extend(other.nodes)
        self.edges.extend(other.edges)
