"""Search, context, trace, and blast-radius queries over a persisted graph."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from crossgraph.models import BOUNDARY_EDGES, Edge, Node, NodeKind
from crossgraph.query.common import BOUNDARY_NODE_KINDS
from crossgraph.query.flow import explain_flow
from crossgraph.query.impact import impact_of_diff
from crossgraph.query.orphans import find_orphan_boundaries
from crossgraph.store import GraphStore


class QueryService:
    def __init__(self, store: GraphStore) -> None:
        self.store = store

    def list_repos(self) -> list[dict[str, Any]]:
        repos = self.store.list_nodes(kind=NodeKind.REPOSITORY)
        result = []
        for repo in repos:
            files = self.store.list_nodes(kind=NodeKind.FILE, repo=repo.name)
            symbols = self.store.list_nodes(kind=NodeKind.SYMBOL, repo=repo.name)
            result.append(
                {
                    "name": repo.name,
                    "id": repo.id,
                    "path": repo.path,
                    "file_count": len(files),
                    "symbol_count": len(symbols),
                }
            )
        return result

    def search_symbols(
        self,
        query: str,
        *,
        kind: str | None = None,
        repo: str | None = None,
        limit: int = 25,
    ) -> list[dict[str, Any]]:
        nodes = self.store.search(query, kind=kind or NodeKind.SYMBOL, limit=limit * 2)
        if kind is None:
            # Prefer symbols but also return SCIP and boundary hits for agent queries.
            extra = self.store.search(query, kind=NodeKind.SCIP_SYMBOL, limit=limit)
            extra.extend(self.store.search(query, limit=limit))
            seen = {node.id for node in nodes}
            for node in extra:
                if node.id not in seen:
                    nodes.append(node)
                    seen.add(node.id)
        filtered = [
            node
            for node in nodes
            if repo is None or node.repo == repo or repo in (node.extra.get("repos") or [])
        ]
        return [node.to_dict() for node in filtered[:limit]]

    def get_symbol_context(self, name_or_id: str) -> dict[str, Any]:
        node = self._resolve_one(name_or_id)
        if node is None:
            return {"error": f"No node found for {name_or_id!r}"}
        outgoing, incoming = self.store.neighbors(node.id)
        neighbor_ids = {edge.dst for edge in outgoing} | {edge.src for edge in incoming}
        neighbors = []
        for neighbor_id in neighbor_ids:
            neighbor = self.store.get_node(neighbor_id)
            if neighbor:
                neighbors.append(neighbor.to_dict())
        file_node = None
        if node.path and node.repo:
            files = [
                item
                for item in self.store.list_nodes(kind=NodeKind.FILE, repo=node.repo)
                if item.path == node.path
            ]
            file_node = files[0].to_dict() if files else None
        return {
            "node": node.to_dict(),
            "file": file_node,
            "outgoing": [edge.to_dict() for edge in outgoing],
            "incoming": [edge.to_dict() for edge in incoming],
            "neighbors": neighbors,
        }

    def list_boundaries(self, kind: str | None = None) -> list[dict[str, Any]]:
        kinds = [kind] if kind else [str(item) for item in BOUNDARY_NODE_KINDS]
        nodes: list[Node] = []
        for item in kinds:
            nodes.extend(self.store.list_nodes(kind=item))
        payload = []
        for node in nodes:
            outgoing, incoming = self.store.neighbors(node.id)
            payload.append(
                {
                    **node.to_dict(),
                    "outgoing": [edge.to_dict() for edge in outgoing],
                    "incoming": [edge.to_dict() for edge in incoming],
                }
            )
        return payload

    def trace_cross_repo(self, name_or_id: str, *, depth: int = 6) -> dict[str, Any]:
        start = self._resolve_one(name_or_id)
        if start is None:
            return {"error": f"No node found for {name_or_id!r}"}
        nodes, edges = self._walk(start.id, depth=depth, boundary_only=True)
        repos = sorted(
            {node.repo for node in nodes if node.repo}
            | {
                str(repo_name)
                for node in nodes
                for repo_name in (node.extra.get("repos") or [])
                if repo_name
            }
        )
        return {
            "start": start.to_dict(),
            "repos": repos,
            "nodes": [node.to_dict() for node in nodes],
            "edges": [edge.to_dict() for edge in edges],
            "hops": _cross_repo_hops(nodes, edges),
        }

    def blast_radius(self, name_or_id: str, *, depth: int = 5) -> dict[str, Any]:
        start = self._resolve_one(name_or_id)
        if start is None:
            return {"error": f"No node found for {name_or_id!r}"}
        nodes, edges = self._walk(start.id, depth=depth, boundary_only=False)
        by_repo: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_kind: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for node in nodes:
            by_kind[str(node.kind)].append(node.to_dict())
            if node.repo:
                by_repo[node.repo].append(node.to_dict())
            elif node.kind in {
                NodeKind.DB_TABLE,
                NodeKind.KAFKA_TOPIC,
                NodeKind.JMS_DESTINATION,
                NodeKind.RABBITMQ_QUEUE,
                NodeKind.RABBITMQ_EXCHANGE,
                NodeKind.NATS_SUBJECT,
                NodeKind.SQS_QUEUE,
                NodeKind.SNS_TOPIC,
                NodeKind.GRPC_SERVICE,
                NodeKind.GRPC_METHOD,
                NodeKind.GRAPHQL_OPERATION,
                NodeKind.K8S_SERVICE,
                NodeKind.INFRA_SERVICE,
                NodeKind.BPMN_PROCESS,
                NodeKind.BPMN_TASK_TOPIC,
                NodeKind.BPMN_MESSAGE,
                NodeKind.DMN_DECISION,
                NodeKind.ARTIFACT,
                NodeKind.SOAP_OPERATION,
                NodeKind.SCHEMA_TYPE,
                NodeKind.REDIS_KEY,
                NodeKind.MONGO_COLLECTION,
                NodeKind.ELASTICSEARCH_INDEX,
                NodeKind.S3_BUCKET,
                NodeKind.SCIP_SYMBOL,
            }:
                by_repo["_shared"].append(node.to_dict())
        return {
            "start": start.to_dict(),
            "depth": depth,
            "affected_repos": sorted(key for key in by_repo if key != "_shared"),
            "nodes": [node.to_dict() for node in nodes],
            "edges": [edge.to_dict() for edge in edges],
            "by_repo": dict(by_repo),
            "by_kind": dict(by_kind),
        }

    def impact_of_diff(
        self,
        repo: str,
        *,
        diff: str | None = None,
        changed_files: list[str] | None = None,
        git_ref: str | None = None,
        max_depth: int = 3,
    ) -> dict[str, Any]:
        return impact_of_diff(
            self.store,
            repo=repo,
            diff=diff,
            changed_files=changed_files,
            git_ref=git_ref,
            max_depth=max_depth,
        )

    def find_orphan_boundaries(
        self,
        *,
        repo: str | None = None,
        kinds: list[str] | None = None,
    ) -> dict[str, Any]:
        return find_orphan_boundaries(self.store, repo=repo, kinds=kinds)

    def explain_flow(
        self,
        start: str,
        *,
        target: str | None = None,
        direction: str = "downstream",
        max_depth: int = 5,
    ) -> dict[str, Any]:
        return explain_flow(
            self.store,
            start=start,
            target=target,
            direction=direction,
            max_depth=max_depth,
            resolve=self._resolve_one,
        )

    def _resolve_one(self, name_or_id: str) -> Node | None:
        direct = self.store.get_node(name_or_id)
        if direct:
            return direct
        matches = self.store.find_nodes_by_name(name_or_id)
        if not matches:
            return None
        # Prefer exact symbol / boundary matches.
        priority = {
            NodeKind.SCIP_SYMBOL: 0,
            NodeKind.SYMBOL: 0,
            NodeKind.HTTP_ENDPOINT: 1,
            NodeKind.DB_TABLE: 1,
            NodeKind.KAFKA_TOPIC: 1,
            NodeKind.JMS_DESTINATION: 1,
            NodeKind.RABBITMQ_QUEUE: 1,
            NodeKind.NATS_SUBJECT: 1,
            NodeKind.SQS_QUEUE: 1,
            NodeKind.SNS_TOPIC: 1,
            NodeKind.GRPC_SERVICE: 1,
            NodeKind.GRPC_METHOD: 1,
            NodeKind.GRAPHQL_OPERATION: 1,
            NodeKind.K8S_SERVICE: 1,
            NodeKind.INFRA_SERVICE: 1,
            NodeKind.BPMN_PROCESS: 1,
            NodeKind.BPMN_TASK_TOPIC: 1,
            NodeKind.BPMN_MESSAGE: 1,
            NodeKind.DMN_DECISION: 1,
            NodeKind.ARTIFACT: 1,
            NodeKind.SOAP_OPERATION: 1,
            NodeKind.SCHEMA_TYPE: 1,
            NodeKind.REDIS_KEY: 1,
            NodeKind.MONGO_COLLECTION: 1,
            NodeKind.ELASTICSEARCH_INDEX: 1,
            NodeKind.S3_BUCKET: 1,
            NodeKind.HTTP_CLIENT_CALL: 2,
            NodeKind.FILE: 3,
            NodeKind.REPOSITORY: 4,
        }
        matches.sort(
            key=lambda node: (
                0
                if node.kind == NodeKind.SCIP_SYMBOL
                and name_or_id in {node.name, node.qualified_name, node.id}
                else priority.get(node.kind, 9),
                node.qualified_name,
            )
        )
        return matches[0]

    def _walk(
        self,
        start_id: str,
        *,
        depth: int,
        boundary_only: bool,
    ) -> tuple[list[Node], list[Edge]]:
        visited: set[str] = set()
        collected_edges: dict[tuple[str, str, str], Edge] = {}
        queue: deque[tuple[str, int]] = deque([(start_id, 0)])
        while queue:
            node_id, dist = queue.popleft()
            if node_id in visited or dist > depth:
                continue
            visited.add(node_id)
            outgoing, incoming = self.store.neighbors(node_id)
            for edge in (*outgoing, *incoming):
                if boundary_only and not _is_trace_edge(edge):
                    continue
                collected_edges[(edge.src, edge.dst, str(edge.kind))] = edge
                nxt = edge.dst if edge.src == node_id else edge.src
                if nxt not in visited:
                    queue.append((nxt, dist + 1))
        nodes = []
        for node_id in visited:
            node = self.store.get_node(node_id)
            if node:
                nodes.append(node)
        return nodes, list(collected_edges.values())


def _is_trace_edge(edge: Edge) -> bool:
    if edge.kind in BOUNDARY_EDGES:
        return True
    # Keep local structure so a boundary hop can be attributed to a file/symbol/repo.
    return str(edge.kind) in {"CONTAINS", "DEFINES"}


def _cross_repo_hops(nodes: list[Node], edges: list[Edge]) -> list[dict[str, Any]]:
    by_id = {node.id: node for node in nodes}
    hops = []
    for edge in edges:
        if edge.kind not in BOUNDARY_EDGES:
            continue
        src = by_id.get(edge.src)
        dst = by_id.get(edge.dst)
        hops.append(
            {
                "kind": str(edge.kind),
                "src": src.to_dict() if src else {"id": edge.src},
                "dst": dst.to_dict() if dst else {"id": edge.dst},
                "from_repo": src.repo if src else None,
                "to_repo": dst.repo if dst else None,
            }
        )
    return hops
