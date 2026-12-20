from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.scip.reader import (
    SYMBOL_ROLE_DEFINITION,
    SYMBOL_ROLE_IMPORT,
    SYMBOL_ROLE_READ_ACCESS,
    SYMBOL_ROLE_WRITE_ACCESS,
    parse_scip_bytes,
    parse_symbol,
)
from scip_wire import encode_index


def test_parse_java_symbol_drops_version_from_canonical() -> None:
    parsed = parse_symbol("scip-java maven com.acme:shared-dto 1.2.0 com/acme/dto/OrderEvent#")
    assert parsed.scheme == "scip-java"
    assert parsed.manager == "maven"
    assert parsed.package == "com.acme:shared-dto"
    assert parsed.version == "1.2.0"
    assert parsed.descriptor == "com/acme/dto/OrderEvent#"
    assert parsed.canonical_symbol == "scip-java maven com.acme:shared-dto com/acme/dto/OrderEvent#"
    bumped = parse_symbol("scip-java maven com.acme:shared-dto 1.3.1 com/acme/dto/OrderEvent#")
    assert bumped.canonical_symbol == parsed.canonical_symbol


def test_parse_typescript_python_and_go_symbols() -> None:
    typescript = parse_symbol("scip-typescript npm @acme/orders 2.0.0 src/order/`OrderService`#")
    assert typescript.scheme == "scip-typescript"
    assert typescript.manager == "npm"
    assert typescript.package == "@acme/orders"
    assert typescript.canonical_symbol == "scip-typescript npm @acme/orders src/order/`OrderService`#"

    python = parse_symbol("scip-python pypi inventory 0.4.0 inventory/service/get_inventory().")
    assert python.scheme == "scip-python"
    assert python.manager == "pypi"
    assert python.package == "inventory"
    assert python.descriptor == "inventory/service/get_inventory()."
    assert "0.4.0" not in python.canonical_symbol

    golang = parse_symbol("scip-go gomod github.com/acme/orders v1.4.2 github.com/acme/orders/Order#")
    assert golang.scheme == "scip-go"
    assert golang.manager == "gomod"
    assert golang.package == "github.com/acme/orders"
    assert golang.version == "v1.4.2"
    assert golang.canonical_symbol == "scip-go gomod github.com/acme/orders github.com/acme/orders/Order#"


def test_parse_escaped_spaces_and_local_symbols() -> None:
    parsed = parse_symbol("scip-java maven com.acme:shared-dto 1.0.0 com/acme/dto/`Order  Event`#")
    assert parsed.descriptor == "com/acme/dto/`Order Event`#"
    local = parse_symbol("local 12", repo="order-service", path="src/Main.java")
    assert local.local is True
    assert local.local_id == "12"
    assert "order-service" in local.canonical_symbol


def test_decode_binary_scip_index_roles_and_relationships() -> None:
    payload = encode_index(
        tool_name="scip-java",
        documents=[
            {
                "relative_path": "src/main/java/com/acme/dto/OrderEvent.java",
                "language": "java",
                "occurrences": [
                    {
                        "symbol": "scip-java maven com.acme:shared-dto 1.2.0 com/acme/dto/OrderEvent#",
                        "roles": SYMBOL_ROLE_DEFINITION,
                        "range": [10, 13, 23],
                    },
                    {
                        "symbol": "scip-java maven com.acme:shared-dto 1.2.0 com/acme/dto/OrderEvent#id.",
                        "roles": SYMBOL_ROLE_READ_ACCESS,
                        "range": [12, 8, 10],
                    },
                ],
                "symbols": [
                    {
                        "symbol": "scip-java maven com.acme:shared-dto 1.2.0 com/acme/dto/OrderEvent#",
                        "display_name": "OrderEvent",
                        "kind": 7,
                        "documentation": ["Shared order DTO."],
                        "relationships": [
                            {
                                "symbol": "scip-java maven com.acme:shared-dto 1.2.0 com/acme/dto/OrderPayload#",
                                "is_implementation": True,
                                "is_reference": True,
                            }
                        ],
                    }
                ],
            }
        ],
    )
    index = parse_scip_bytes(payload)
    assert index.metadata.tool_name == "scip-java"
    assert len(index.documents) == 1
    document = index.documents[0]
    assert document.relative_path.endswith("OrderEvent.java")
    definition = document.occurrences[0]
    assert definition.is_definition
    assert definition.range is not None
    assert definition.range.start_line == 10
    assert document.occurrences[1].symbol_roles & SYMBOL_ROLE_READ_ACCESS
    info = document.symbols[0]
    assert info.display_name == "OrderEvent"
    assert info.kind == 7
    assert info.relationships[0].is_implementation
    assert info.relationships[0].is_reference
    assert SYMBOL_ROLE_IMPORT == 0x2
    assert SYMBOL_ROLE_WRITE_ACCESS == 0x4


def test_load_scip_index_from_config(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    repo = workspace / "shared-dto"
    repo.mkdir(parents=True)
    index_path = workspace / "indexes" / "shared-dto.scip"
    index_path.parent.mkdir()
    index_path.write_bytes(b"placeholder")
    config_path = workspace / "crossgraph.yaml"
    config_path.write_text(
        "\n".join(
            [
                "name: scip-demo",
                "repos:",
                "  - name: shared-dto",
                "    path: ./shared-dto",
                "    scip_index: ./indexes/shared-dto.scip",
                "database:",
                "  url: sqlite:///./.crossgraph/graph.db",
            ]
        ),
        encoding="utf-8",
    )
    config = load_config(config_path=config_path)
    assert config.repos[0].scip_index == index_path.resolve()
