"""CrossGraph: multi-repo code and system graph engine."""

from importlib.metadata import PackageNotFoundError, version

from crossgraph.models import Edge, EdgeKind, Node, NodeKind

__all__ = ["Edge", "EdgeKind", "Node", "NodeKind", "__version__", "package_version"]


def package_version() -> str:
    """Return the installed distribution version from package metadata."""
    try:
        return version("crossgraph")
    except PackageNotFoundError:
        return __version__


__version__ = "0.6.1"
