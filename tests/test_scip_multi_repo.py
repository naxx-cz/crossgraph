from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from crossgraph.cli import app
from crossgraph.config import load_config
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace
from crossgraph.scip.importer import import_scip_path, import_scip_repo
from crossgraph.scip.reader import (
    SYMBOL_ROLE_DEFINITION,
    SYMBOL_ROLE_IMPORT,
    SYMBOL_ROLE_READ_ACCESS,
)
from crossgraph.store import open_store
from scip_wire import encode_index

runner = CliRunner()

ORDER_EVENT = "scip-java maven com.acme:shared-dto 1.2.0 com/acme/dto/OrderEvent#"
ORDER_EVENT_BUMP = "scip-java maven com.acme:shared-dto 1.3.0 com/acme/dto/OrderEvent#"
ORDER_PAYLOAD = "scip-java maven com.acme:shared-dto 1.2.0 com/acme/dto/OrderPayload#"
ORDER_HANDLER = "scip-java maven com.acme:order-service 0.9.0 com/acme/orders/OrderHandler#"


def _write_repo(root: Path, name: str, files: dict[str, str]) -> Path:
    repo = root / name
    for relative, source in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return repo


def _workspace(tmp_path: Path) -> tuple[Path, Path]:
    workspace = tmp_path / "workspace"
    _write_repo(
        workspace,
        "shared-dto",
        {
            "src/main/java/com/acme/dto/OrderPayload.java": (
                "package com.acme.dto;\n"
                "public interface OrderPayload {\n"
                "    String id();\n"
                "}\n"
            ),
            "src/main/java/com/acme/dto/OrderEvent.java": (
                "package com.acme.dto;\n"
                "public class OrderEvent implements OrderPayload {\n"
                "    public String id() { return \"1\"; }\n"
                "}\n"
            ),
        },
    )
    _write_repo(
        workspace,
        "order-service",
        {
            "src/main/java/com/acme/orders/OrderHandler.java": (
                "package com.acme.orders;\n"
                "import com.acme.dto.OrderEvent;\n"
                "import com.acme.dto.OrderPayload;\n"
                "public class OrderHandler implements OrderPayload {\n"
                "    public String handle(OrderEvent event) { return event.id(); }\n"
                "    public String id() { return \"handler\"; }\n"
                "}\n"
            ),
        },
    )
    indexes = workspace / "indexes"
    indexes.mkdir()
    (indexes / "shared-dto.scip").write_bytes(_shared_dto_index())
    (indexes / "order-service.scip").write_bytes(_order_service_index(ORDER_EVENT_BUMP))
    config = workspace / "crossgraph.yaml"
    db_path = workspace / ".crossgraph" / "graph.db"
    config.write_text(
        "\n".join(
            [
                "name: scip-multi-repo",
                "repos:",
                "  - name: shared-dto",
                "    path: ./shared-dto",
                "    scip_index: ./indexes/shared-dto.scip",
                "  - name: order-service",
                "    path: ./order-service",
                "    scip_index: ./indexes/order-service.scip",
                "database:",
                f"  url: sqlite:///{db_path}",
            ]
        ),
        encoding="utf-8",
    )
    return workspace, db_path


def _shared_dto_index() -> bytes:
    return encode_index(
        tool_name="scip-java",
        documents=[
            {
                "relative_path": "src/main/java/com/acme/dto/OrderPayload.java",
                "language": "java",
                "occurrences": [
                    {
                        "symbol": ORDER_PAYLOAD,
                        "roles": SYMBOL_ROLE_DEFINITION,
                        "range": [1, 17, 29],
                    }
                ],
                "symbols": [
                    {
                        "symbol": ORDER_PAYLOAD,
                        "display_name": "OrderPayload",
                        "kind": 21,
                        "documentation": ["Shared payload contract."],
                    }
                ],
            },
            {
                "relative_path": "src/main/java/com/acme/dto/OrderEvent.java",
                "language": "java",
                "occurrences": [
                    {
                        "symbol": ORDER_EVENT,
                        "roles": SYMBOL_ROLE_DEFINITION,
                        "range": [1, 13, 23],
                    },
                    {
                        "symbol": ORDER_PAYLOAD,
                        "roles": SYMBOL_ROLE_READ_ACCESS,
                        "range": [1, 35, 47],
                    },
                ],
                "symbols": [
                    {
                        "symbol": ORDER_EVENT,
                        "display_name": "OrderEvent",
                        "kind": 7,
                        "documentation": ["Shared order DTO."],
                        "relationships": [
                            {
                                "symbol": ORDER_PAYLOAD,
                                "is_implementation": True,
                            }
                        ],
                    }
                ],
            },
        ],
    )


def _order_service_index(order_event_symbol: str) -> bytes:
    return encode_index(
        tool_name="scip-java",
        documents=[
            {
                "relative_path": "src/main/java/com/acme/orders/OrderHandler.java",
                "language": "java",
                "occurrences": [
                    {
                        "symbol": ORDER_HANDLER,
                        "roles": SYMBOL_ROLE_DEFINITION,
                        "range": [3, 13, 25],
                    },
                    {
                        "symbol": order_event_symbol,
                        "roles": SYMBOL_ROLE_IMPORT,
                        "range": [1, 7, 32],
                    },
                    {
                        "symbol": order_event_symbol,
                        "roles": SYMBOL_ROLE_READ_ACCESS,
                        "range": [4, 26, 36],
                    },
                    {
                        "symbol": ORDER_PAYLOAD,
                        "roles": SYMBOL_ROLE_READ_ACCESS,
                        "range": [3, 37, 49],
                    },
                ],
                "symbols": [
                    {
                        "symbol": ORDER_HANDLER,
                        "display_name": "OrderHandler",
                        "kind": 7,
                        "relationships": [
                            {
                                "symbol": ORDER_PAYLOAD,
                                "is_implementation": True,
                            }
                        ],
                    }
                ],
            }
        ],
        external_symbols=[
            {
                "symbol": order_event_symbol,
                "display_name": "OrderEvent",
                "kind": 7,
                "documentation": ["Shared order DTO."],
            }
        ],
    )


def test_scip_cross_repo_trace_blast_radius_and_idempotent_reimport(tmp_path: Path) -> None:
    workspace, db_path = _workspace(tmp_path)
    config = load_config(config_path=workspace / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=f"sqlite:///{db_path}")
    try:
        symbols = store.list_nodes(kind=NodeKind.SCIP_SYMBOL)
        names = {node.name for node in symbols}
        assert {"OrderEvent", "OrderPayload", "OrderHandler"} <= names
        order_event = next(node for node in symbols if node.name == "OrderEvent")
        assert order_event.extra["source"] == "scip"
        assert order_event.extra["canonical_symbol"] == (
            "scip-java maven com.acme:shared-dto com/acme/dto/OrderEvent#"
        )
        assert "1.2.0" not in order_event.qualified_name

        defines = store.list_edges(kind=EdgeKind.SCIP_DEFINES)
        references = store.list_edges(kind=EdgeKind.SCIP_REFERENCES)
        implements = store.list_edges(kind=EdgeKind.SCIP_IMPLEMENTS)
        assert defines and references and implements
        assert all(edge.extra.get("source") == "scip" for edge in defines + references + implements)

        define_repos = {
            store.get_node(edge.src).repo
            for edge in defines
            if store.get_node(edge.src) and edge.dst == order_event.id
        }
        reference_repos = {
            store.get_node(edge.src).repo
            for edge in references
            if store.get_node(edge.src) and edge.dst == order_event.id
        }
        assert "shared-dto" in define_repos
        assert "order-service" in reference_repos

        queries = QueryService(store)
        hits = queries.search_symbols("OrderEvent")
        assert any(item["kind"] == NodeKind.SCIP_SYMBOL and item["extra"]["source"] == "scip" for item in hits)

        boundaries = queries.list_boundaries(kind=NodeKind.SCIP_SYMBOL)
        assert any(item["name"] == "OrderEvent" and item["extra"]["source"] == "scip" for item in boundaries)

        trace = queries.trace_cross_repo("OrderEvent")
        assert "error" not in trace
        assert "shared-dto" in trace["repos"]
        assert "order-service" in trace["repos"]
        assert any(edge["kind"] == EdgeKind.SCIP_REFERENCES for edge in trace["edges"])
        assert any(edge.get("extra", {}).get("source") == "scip" for edge in trace["edges"])

        blast = queries.blast_radius("OrderEvent")
        assert "shared-dto" in blast["affected_repos"]
        assert "order-service" in blast["affected_repos"]

        payload_blast = queries.blast_radius("OrderPayload")
        assert "shared-dto" in payload_blast["affected_repos"]
        assert "order-service" in payload_blast["affected_repos"]

        treesitter_before = {
            (node.repo, node.name) for node in store.list_nodes(kind=NodeKind.SYMBOL)
        }
        assert ("shared-dto", "OrderEvent") in treesitter_before
        scip_before = len(store.list_nodes(kind=NodeKind.SCIP_SYMBOL))
        define_before = len(store.list_edges(kind=EdgeKind.SCIP_DEFINES))

        import_scip_repo(
            store,
            repo_name="shared-dto",
            index_path=workspace / "indexes" / "shared-dto.scip",
            repo_path=workspace / "shared-dto",
        )
        treesitter_after = {
            (node.repo, node.name) for node in store.list_nodes(kind=NodeKind.SYMBOL)
        }
        assert treesitter_after == treesitter_before
        assert len(store.list_nodes(kind=NodeKind.SCIP_SYMBOL)) == scip_before
        assert len(store.list_edges(kind=EdgeKind.SCIP_DEFINES)) == define_before
        again = QueryService(store).trace_cross_repo("OrderEvent")
        assert "order-service" in again["repos"]
    finally:
        store.close()


def test_cli_import_scip_directory_and_scan_config(tmp_path: Path) -> None:
    workspace, db_path = _workspace(tmp_path)
    scan = runner.invoke(
        app,
        [
            "scan",
            "--config",
            str(workspace / "crossgraph.yaml"),
            "--workspace",
            str(workspace),
            "--db-url",
            f"sqlite:///{db_path}",
        ],
    )
    assert scan.exit_code == 0, scan.output
    store = open_store(f"sqlite:///{db_path}")
    try:
        assert store.list_nodes(kind=NodeKind.SCIP_SYMBOL)
    finally:
        store.close()

    imported = runner.invoke(
        app,
        [
            "import-scip",
            str(workspace / "indexes"),
            "--config",
            str(workspace / "crossgraph.yaml"),
            "--workspace",
            str(workspace),
            "--db-url",
            f"sqlite:///{db_path}",
        ],
    )
    assert imported.exit_code == 0, imported.output
    payload = json.loads(imported.output)
    repos = {item["repo"] for item in payload["imported"]}
    assert repos == {"shared-dto", "order-service"}

    store = open_store(f"sqlite:///{db_path}")
    try:
        results = import_scip_path(
            store,
            workspace / "indexes" / "order-service.scip",
            repo_name="order-service",
            config=load_config(config_path=workspace / "crossgraph.yaml"),
        )
        assert results[0].references >= 1
        queries = QueryService(store)
        blast = queries.blast_radius("OrderEvent")
        assert "order-service" in blast["affected_repos"]
        symbols = [node for node in store.list_nodes(kind=NodeKind.SYMBOL) if node.repo == "order-service"]
        assert any(node.name == "OrderHandler" for node in symbols)
    finally:
        store.close()
