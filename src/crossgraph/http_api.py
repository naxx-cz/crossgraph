"""Read-only JSON API for repository overview, graph browsing, and blast radius."""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from crossgraph.diagram import export_blast, normalize_export_format
from crossgraph.query.browse import (
    blast_radius_payload,
    dependency_graph,
    list_repos_overview,
    node_detail,
    repo_detail,
    search_nodes,
)

API_INDEX = {
    "name": "CrossGraph JSON API",
    "read_only": True,
    "endpoints": [
        {"method": "GET", "path": "/api", "detail": "This catalog"},
        {"method": "GET", "path": "/api/repos", "detail": "Configured repositories, scan metadata, and counts"},
        {"method": "GET", "path": "/api/repos/{name}", "detail": "One repository with boundaries and cross-repo links"},
        {
            "method": "GET",
            "path": "/api/graph",
            "detail": "Repo-level dependency graph. Pass repo=NAME to drill down to boundary nodes.",
        },
        {"method": "GET", "path": "/api/search", "detail": "Search nodes by name, path, or identifier"},
        {"method": "GET", "path": "/api/nodes/{id}", "detail": "Node detail with incoming and outgoing edges"},
        {
            "method": "GET",
            "path": "/api/blast-radius",
            "detail": "Blast radius for a node. Query: id, depth, format=json|mermaid|html",
        },
    ],
}


def register_http_api(mcp: Any) -> None:
    """Attach read-only JSON routes to the FastMCP HTTP app."""

    @mcp.custom_route("/api", methods=["GET"])
    async def api_index(_request: Request) -> JSONResponse:
        return JSONResponse(API_INDEX)

    @mcp.custom_route("/api/repos", methods=["GET"])
    async def api_repos(_request: Request) -> JSONResponse:
        from crossgraph.mcp_server import _runtime_config, get_queries

        return JSONResponse(list_repos_overview(get_queries(), _runtime_config()))

    @mcp.custom_route("/api/repos/{name}", methods=["GET"])
    async def api_repo_detail(request: Request) -> JSONResponse:
        from crossgraph.mcp_server import _runtime_config, get_queries

        name = unquote(str(request.path_params.get("name") or ""))
        payload = repo_detail(get_queries(), name, _runtime_config())
        if payload.get("error"):
            return JSONResponse(payload, status_code=404)
        return JSONResponse(payload)

    @mcp.custom_route("/api/graph", methods=["GET"])
    async def api_graph(request: Request) -> JSONResponse:
        from crossgraph.mcp_server import get_queries

        repo = (request.query_params.get("repo") or "").strip() or None
        if repo:
            overview_names = {item["name"] for item in get_queries().list_repos()}
            if repo not in overview_names:
                # Still allow drill-down when the repo exists only in scan state.
                detail = repo_detail(get_queries(), repo)
                if detail.get("error"):
                    return JSONResponse({"error": f"No repository found for {repo!r}"}, status_code=404)
        return JSONResponse(dependency_graph(get_queries(), repo=repo))

    @mcp.custom_route("/api/search", methods=["GET"])
    async def api_search(request: Request) -> JSONResponse:
        from crossgraph.mcp_server import get_queries

        query = (request.query_params.get("q") or request.query_params.get("query") or "").strip()
        if not query:
            return JSONResponse({"error": "Query parameter q is required."}, status_code=400)
        kind = (request.query_params.get("kind") or "").strip() or None
        repo = (request.query_params.get("repo") or "").strip() or None
        limit = _int_param(request, "limit", default=25, minimum=1, maximum=200)
        if isinstance(limit, JSONResponse):
            return limit
        return JSONResponse(search_nodes(get_queries(), query, kind=kind, repo=repo, limit=limit))

    @mcp.custom_route("/api/nodes/{node_id:path}", methods=["GET"])
    async def api_node_detail(request: Request) -> JSONResponse:
        from crossgraph.mcp_server import get_queries

        node_id = unquote(str(request.path_params.get("node_id") or "")).strip()
        if not node_id:
            node_id = (request.query_params.get("id") or "").strip()
        if not node_id:
            return JSONResponse({"error": "Node id is required."}, status_code=400)
        payload = node_detail(get_queries(), node_id)
        if payload.get("error"):
            return JSONResponse(payload, status_code=404)
        return JSONResponse(payload)

    @mcp.custom_route("/api/blast-radius", methods=["GET"])
    async def api_blast_radius(request: Request) -> Response:
        from crossgraph.mcp_server import get_queries

        name_or_id = (
            request.query_params.get("id")
            or request.query_params.get("name_or_id")
            or request.query_params.get("q")
            or ""
        ).strip()
        if not name_or_id:
            return JSONResponse({"error": "Query parameter id is required."}, status_code=400)
        depth = _int_param(request, "depth", default=5, minimum=1, maximum=12)
        if isinstance(depth, JSONResponse):
            return depth
        try:
            export_fmt = normalize_export_format(request.query_params.get("format"))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        payload = blast_radius_payload(get_queries(), name_or_id, depth=depth)
        if payload.get("error"):
            return JSONResponse(payload, status_code=404)
        if export_fmt == "json":
            return JSONResponse(payload)
        max_items = _int_param(request, "max_items", default=25, minimum=1, maximum=200)
        if isinstance(max_items, JSONResponse):
            return max_items
        exported = export_blast(
            payload,
            fmt=export_fmt,
            max_items=max_items,
            include_evidence=True,
        )
        if export_fmt == "html":
            html = str(exported.get("html") or "")
            return Response(html, media_type="text/html; charset=utf-8")
        return JSONResponse(exported)


def _int_param(
    request: Request,
    name: str,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int | JSONResponse:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        return JSONResponse({"error": f"Query parameter {name} must be an integer."}, status_code=400)
    if value < minimum or value > maximum:
        return JSONResponse(
            {"error": f"Query parameter {name} must be between {minimum} and {maximum}."},
            status_code=400,
        )
    return value
