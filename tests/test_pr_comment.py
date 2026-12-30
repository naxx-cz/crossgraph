from __future__ import annotations

from pathlib import Path

from crossgraph.config import load_config
from crossgraph.pr_comment import COMMENT_MARKER, enrich_impact, render_comment
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "multi-repo"

ORDER_EVENTS_DIFF = """\
diff --git a/src/main/java/com/example/orders/OrderEvents.java b/src/main/java/com/example/orders/OrderEvents.java
--- a/src/main/java/com/example/orders/OrderEvents.java
+++ b/src/main/java/com/example/orders/OrderEvents.java
@@ -12,6 +12,6 @@ public class OrderEvents {
     }
 
     public void publishCreated(Order order) {
-        kafkaTemplate.send("order-events", order.getSku());
+        kafkaTemplate.send("orders.created", order.getSku());
     }
 }
"""


def _impact_payload() -> dict:
    return {
        "repo": "order-service",
        "summary": "Change in order-service (diff) touches 1 file(s): OrderEvents.java.",
        "changed_files": [{"path": "src/main/java/com/example/orders/OrderEvents.java"}],
        "touched_boundaries": {
            "kafka_topic": [
                {
                    "id": "kafka_topic:order-events",
                    "kind": "kafka_topic",
                    "name": "order-events",
                    "confidence": 0.92,
                    "rule": "kafka_topic_name",
                    "line_overlap": True,
                    "evidence_sites": [
                        {
                            "repo": "order-service",
                            "path": "src/main/java/com/example/orders/OrderEvents.java",
                            "line": 15,
                        },
                        {"repo": "inventory-service", "path": "app/messaging.py", "line": 11},
                        {"repo": "fulfillment", "path": "main.go", "line": 28},
                    ],
                }
            ],
            "http_endpoint": [
                {
                    "id": "http_endpoint:order-service:POST /api/orders",
                    "kind": "http_endpoint",
                    "name": "POST /api/orders",
                    "confidence": 0.96,
                    "rule": "http_method_path_exact",
                    "evidence_sites": [
                        {
                            "repo": "order-service",
                            "path": "src/main/java/com/example/orders/OrderController.java",
                            "line": 25,
                        }
                    ],
                }
            ],
            "db_table": [
                {
                    "id": "db_table:orders",
                    "kind": "db_table",
                    "name": "orders",
                    "confidence": 0.9,
                    "rule": "sql_table_name",
                    "evidence_sites": [
                        {
                            "repo": "order-service",
                            "path": "src/main/java/com/example/orders/OrderRepository.java",
                            "line": 8,
                        }
                    ],
                }
            ],
            "k8s_service": [
                {
                    "id": "k8s_service:order-service",
                    "kind": "k8s_service",
                    "name": "order-service",
                    "confidence": 0.85,
                    "rule": "artifact_or_infra_dependency",
                    "evidence_sites": [
                        {"repo": "order-service", "path": "k8s/service.yaml", "line": 4}
                    ],
                }
            ],
        },
        "impacted_repos": [
            {
                "repo": "order-service",
                "distance": 0,
                "risk": "high",
                "files": ["src/main/java/com/example/orders/OrderEvents.java"],
                "boundaries": ["order-events"],
            },
            {
                "repo": "fulfillment",
                "distance": 1,
                "risk": "high",
                "files": ["main.go"],
                "boundaries": ["order-events"],
            },
            {
                "repo": "inventory-service",
                "distance": 1,
                "risk": "high",
                "files": ["app/messaging.py"],
                "boundaries": ["order-events"],
            },
            {
                "repo": "frontend",
                "distance": 2,
                "risk": "medium",
                "files": ["src/api/orders.ts"],
                "boundaries": ["POST /api/orders"],
            },
        ],
    }


def test_render_comment_groups_boundaries_and_repositories() -> None:
    markdown = render_comment(
        _impact_payload(),
        token_budget=4000,
        max_items=25,
        link_context={
            "server_url": "https://github.com",
            "github_repository": "naxx-cz/orders",
            "origin_repo": "order-service",
            "head_sha": "abc123",
        },
    )
    assert markdown.startswith(COMMENT_MARKER)
    assert "### Affected boundaries" in markdown
    assert "#### HTTP endpoints" in markdown
    assert "#### Kafka topics" in markdown
    assert "#### SQL tables" in markdown
    assert "#### Kubernetes services" in markdown
    assert markdown.index("#### HTTP endpoints") < markdown.index("#### Kafka topics")
    assert "confidence 0.92" in markdown
    assert "rule `kafka_topic_name`" in markdown
    assert "[`src/main/java/com/example/orders/OrderEvents.java:15`](https://github.com/naxx-cz/orders/blob/abc123/" in markdown
    assert "### Impact by repository" in markdown
    assert markdown.index("#### `order-service`") < markdown.index("#### `fulfillment`")
    assert "#### `inventory-service` (high, hop 1)" in markdown
    assert "#### `frontend` (medium, hop 2)" in markdown
    assert "No cross-repo boundaries were found" not in markdown


def test_render_comment_truncates_with_more_note() -> None:
    markdown = render_comment(_impact_payload(), token_budget=4000, max_items=3)
    assert "more" in markdown
    assert "omitted to stay within the comment budget." in markdown
    listed_boundaries = markdown.count("confidence ")
    listed_repos = markdown.count("(high,") + markdown.count("(medium,")
    assert listed_boundaries + listed_repos <= 3
    assert "POST /api/orders" in markdown


def test_render_comment_token_budget_truncates() -> None:
    markdown = render_comment(_impact_payload(), token_budget=256, max_items=25)
    assert "omitted to stay within the comment budget." in markdown
    assert COMMENT_MARKER in markdown
    assert len(markdown) < len(render_comment(_impact_payload(), token_budget=4000, max_items=25))


def test_render_comment_empty_result() -> None:
    markdown = render_comment(
        {
            "repo": "order-service",
            "summary": "Change in order-service (diff) touches 1 file(s): README.md.",
            "changed_files": [{"path": "README.md"}],
            "touched_boundaries": {},
            "impacted_repos": [],
        }
    )
    assert COMMENT_MARKER in markdown
    assert "No cross-repo boundaries were found in this diff." in markdown
    assert "### Affected boundaries" not in markdown
    assert "omitted to stay within the comment budget." not in markdown


def test_fixture_comment_includes_real_kafka_evidence(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'graph.db'}"
    config = load_config(config_path=FIXTURE / "crossgraph.yaml")
    _graph, store = scan_workspace(config=config, db_url=db_url)
    try:
        impact = QueryService(store).impact_of_diff("order-service", diff=ORDER_EVENTS_DIFF)
        assert "error" not in impact
        enriched = enrich_impact(store, impact)
        markdown = render_comment(
            enriched,
            link_context={
                "server_url": "https://github.com",
                "github_repository": "naxx-cz/crossgraph",
                "origin_repo": "order-service",
                "head_sha": "main",
                "path_prefixes": {
                    "order-service": "tests/fixtures/multi-repo/order-service",
                    "inventory-service": "tests/fixtures/multi-repo/inventory-service",
                    "fulfillment": "tests/fixtures/multi-repo/fulfillment",
                    "frontend": "tests/fixtures/multi-repo/frontend",
                },
                "repo_github": {
                    "order-service": "naxx-cz/crossgraph",
                    "inventory-service": "naxx-cz/crossgraph",
                    "fulfillment": "naxx-cz/crossgraph",
                    "frontend": "naxx-cz/crossgraph",
                },
                "repo_shas": {
                    "order-service": "main",
                    "inventory-service": "main",
                    "fulfillment": "main",
                    "frontend": "main",
                },
            },
        )
    finally:
        store.close()
    assert "order-events" in markdown
    assert "kafka_topic_name" in markdown
    assert "fulfillment" in markdown
    assert "inventory-service" in markdown
    assert "OrderEvents.java" in markdown
    assert "confidence 0.92" in markdown
    topics = enriched["touched_boundaries"]["kafka_topic"]
    kafka = next(item for item in topics if item["name"] == "order-events")
    assert kafka["rule"] == "kafka_topic_name"
    assert kafka["confidence"] >= 0.9
    repos = {site.get("repo") for site in kafka["evidence_sites"]}
    assert {"order-service", "inventory-service", "fulfillment"} <= repos
