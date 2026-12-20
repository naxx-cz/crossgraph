from __future__ import annotations

import shutil
from pathlib import Path

from crossgraph.config import load_config
from crossgraph.ids import artifact_id
from crossgraph.models import EdgeKind, NodeKind
from crossgraph.query import QueryService
from crossgraph.scanner import reindex_workspace, scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "artifacts-multi-repo"


def test_artifact_cross_repo_links_trace_and_blast_radius(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        artifacts = {node.qualified_name: node for node in store.list_nodes(kind=NodeKind.ARTIFACT)}
        assert "maven:com.acme:platform-bom" in artifacts
        assert artifacts["maven:com.acme:platform-bom"].extra.get("is_bom") is True
        assert artifacts["maven:com.acme:common-dto"].extra.get("internal") is True
        assert artifacts["npm:@acme/contracts"].extra.get("internal") is True
        assert artifacts["go:github.com/acme/contracts"].extra.get("internal") is True
        assert artifacts["pypi:acme-contracts"].extra.get("internal") is True
        assert artifacts["nuget:Acme.Contracts"].extra.get("internal") is True
        assert artifacts["maven:org.springframework.boot:spring-boot-starter-web"].extra.get("internal") is False
        assert artifacts["npm:react"].extra.get("internal") is False

        provides = store.list_edges(kind=EdgeKind.PROVIDES_ARTIFACT)
        depends = store.list_edges(kind=EdgeKind.DEPENDS_ON_ARTIFACT)
        boms = store.list_edges(kind=EdgeKind.IMPORTS_BOM)
        assert provides and depends and boms

        dto_consumers = {
            store.get_node(edge.src).repo
            for edge in depends
            if edge.dst == artifact_id("maven:com.acme:common-dto") and store.get_node(edge.src)
        }
        assert "spring-orders" in dto_consumers
        assert "gradle-billing" in dto_consumers

        bom_importers = {
            store.get_node(edge.src).repo
            for edge in boms
            if edge.dst == artifact_id("maven:com.acme:platform-bom") and store.get_node(edge.src)
        }
        assert "spring-orders" in bom_importers
        assert "gradle-billing" in bom_importers

        queries = QueryService(store)
        artifact_boundaries = queries.list_boundaries(kind=NodeKind.ARTIFACT)
        assert any(item["qualified_name"] == "maven:com.acme:common-dto" for item in artifact_boundaries)
        assert any(item["qualified_name"] == "npm:@acme/contracts" for item in artifact_boundaries)

        dto_trace = queries.trace_cross_repo("maven:com.acme:common-dto")
        assert "error" not in dto_trace
        assert "common-dto" in dto_trace["repos"]
        assert "spring-orders" in dto_trace["repos"]
        assert "gradle-billing" in dto_trace["repos"]

        npm_trace = queries.trace_cross_repo("npm:@acme/contracts")
        assert "contracts-npm" in npm_trace["repos"]
        assert "frontend" in npm_trace["repos"]
        assert "nest-orders" in npm_trace["repos"]

        dto_blast = queries.blast_radius("common-dto")
        dto_affected = set(dto_blast["affected_repos"])
        assert "common-dto" in dto_affected
        assert "spring-orders" in dto_affected
        assert "gradle-billing" in dto_affected

        bom_blast = queries.blast_radius("platform-bom")
        bom_affected = set(bom_blast["affected_repos"])
        assert "platform-bom" in bom_affected
        assert "spring-orders" in bom_affected
        assert "gradle-billing" in bom_affected

        npm_blast = queries.blast_radius("@acme/contracts")
        npm_affected = set(npm_blast["affected_repos"])
        assert "contracts-npm" in npm_affected
        assert "frontend" in npm_affected
        assert "nest-orders" in npm_affected

        go_blast = queries.blast_radius("github.com/acme/contracts")
        go_affected = set(go_blast["affected_repos"])
        assert "go-contracts" in go_affected
        assert "go-fulfillment" in go_affected
    finally:
        store.close()


def test_incremental_manifest_change_updates_artifact_edges(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURE, workspace)
    db_path = workspace / ".crossgraph" / "graph.db"
    config_path = workspace / "crossgraph.yaml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace(
            "sqlite:///./.crossgraph/graph.db",
            f"sqlite:///{db_path}",
        ),
        encoding="utf-8",
    )
    config = load_config(config_path=config_path)
    first = reindex_workspace(config=config, db_url=config.resolved_db_url(), full=True)
    first.store.close()

    pom = workspace / "spring-orders" / "pom.xml"
    pom.write_text(
        pom.read_text(encoding="utf-8").replace(
            "<artifactId>common-dto</artifactId>",
            "<artifactId>common-dto-v2</artifactId>",
        ),
        encoding="utf-8",
    )
    package_json = workspace / "frontend" / "package.json"
    package_json.write_text(
        package_json.read_text(encoding="utf-8").replace("@acme/contracts", "@acme/contracts-v2"),
        encoding="utf-8",
    )
    go_mod = workspace / "go-fulfillment" / "go.mod"
    go_mod.write_text(
        go_mod.read_text(encoding="utf-8").replace("github.com/acme/contracts", "github.com/acme/contracts/v2"),
        encoding="utf-8",
    )

    second = reindex_workspace(config=config, db_url=config.resolved_db_url(), full=False)
    try:
        assert second.stats.files_modified >= 3
        depends = second.store.list_edges(kind=EdgeKind.DEPENDS_ON_ARTIFACT)
        spring_targets = {
            edge.dst
            for edge in depends
            if second.store.get_node(edge.src) and second.store.get_node(edge.src).repo == "spring-orders"
        }
        assert artifact_id("maven:com.acme:common-dto-v2") in spring_targets
        assert artifact_id("maven:com.acme:common-dto") not in spring_targets

        frontend_targets = {
            edge.dst
            for edge in depends
            if second.store.get_node(edge.src) and second.store.get_node(edge.src).repo == "frontend"
        }
        assert artifact_id("npm:@acme/contracts-v2") in frontend_targets
        assert artifact_id("npm:@acme/contracts") not in frontend_targets

        go_targets = {
            edge.dst
            for edge in depends
            if second.store.get_node(edge.src) and second.store.get_node(edge.src).repo == "go-fulfillment"
        }
        assert artifact_id("go:github.com/acme/contracts/v2") in go_targets
        assert artifact_id("go:github.com/acme/contracts") not in go_targets

        queries = QueryService(second.store)
        dto_blast = queries.blast_radius("common-dto")
        dto_affected = set(dto_blast["affected_repos"])
        assert "gradle-billing" in dto_affected
        remaining_spring_dto = [
            edge
            for edge in depends
            if edge.dst == artifact_id("maven:com.acme:common-dto")
            and second.store.get_node(edge.src)
            and second.store.get_node(edge.src).repo == "spring-orders"
        ]
        assert remaining_spring_dto == []
    finally:
        second.store.close()
