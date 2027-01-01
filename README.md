# CrossGraph

CrossGraph is an open-source multi-repo code and system graph engine with an MCP server for AI coding agents and Kubernetes agent harnesses.

It indexes many repositories into one graph: source symbols, HTTP APIs, OpenAPI / Swagger contracts, SQL tables, schema migrations, Kafka, RabbitMQ, NATS, SQS / SNS, gRPC, GraphQL, Kubernetes / Helm / Compose wiring, BPMN / DMN workflows, published library artifacts, SOAP / WSDL / XSD, Avro / JSON Schema, Redis, MongoDB, Elasticsearch, S3, and optional compiler-grade SCIP symbols. Agents can search, trace cross-repo calls, and compute blast radius before changing code.

## Quick start

### uvx in 60 seconds

Requires [uv](https://docs.astral.sh/uv/). After the package is on PyPI, `uvx` runs CrossGraph without a clone:

```bash
uvx crossgraph init
# edit crossgraph.yaml, then:
uvx crossgraph scan
uvx crossgraph search OrderController
uvx crossgraph serve --transport stdio
```

Pin a release with `uvx crossgraph==0.2.0 serve --transport stdio`. MCP client configs that launch `uvx` are in [docs/mcp-clients.md](docs/mcp-clients.md). PyPI uploads happen when a GitHub release is published and Trusted Publishing is configured.

### Local uv in 60 seconds

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/). Use this path to run the bundled demo workspace from a checkout:

```bash
git clone https://github.com/naxx-cz/crossgraph.git && cd crossgraph
uv sync --extra dev
uv run crossgraph scan --config tests/fixtures/multi-repo/crossgraph.yaml --workspace tests/fixtures/multi-repo
uv run crossgraph search OrderController --config tests/fixtures/multi-repo/crossgraph.yaml --workspace tests/fixtures/multi-repo
uv run crossgraph serve --transport stdio --config tests/fixtures/multi-repo/crossgraph.yaml --workspace tests/fixtures/multi-repo
```

For your own workspace: `uv run crossgraph init`, edit `crossgraph.yaml`, then `uv run crossgraph scan`. Full walkthrough: [docs/getting-started.md](docs/getting-started.md).

### Docker Compose in 60 seconds

Requires Docker and Docker Compose.

```bash
cp .env.example .env
mkdir -p repos scip
# clone repositories into ./repos/<name> and point crossgraph.yaml at ./repos/<name>
docker compose up --build
docker compose exec crossgraph crossgraph scan --workspace /workspace --config /workspace/crossgraph.yaml
curl -sS http://127.0.0.1:8080/health
```

MCP endpoint: `http://localhost:8080/mcp`. Set `CROSSGRAPH_API_TOKEN` before exposing HTTP beyond loopback. Details: [docs/docker-and-kubernetes.md](docs/docker-and-kubernetes.md).

## Example output

After scanning the bundled demo workspace (`tests/fixtures/multi-repo`), this command reports the blast radius of renaming the Kafka topic in `order-service` `OrderEvents.java` from `order-events` to `orders.created`:

```bash
uv run crossgraph scan \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo

cat > /tmp/order-events.diff << 'EOF'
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
EOF

uv run crossgraph impact-diff \
  --repo order-service \
  --diff /tmp/order-events.diff \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

Abridged real output:

```json
{
  "repo": "order-service",
  "source": "diff",
  "changed_files": [
    {
      "path": "src/main/java/com/example/orders/OrderEvents.java"
    }
  ],
  "touched_boundaries": {
    "kafka_topic": [
      {
        "id": "kafka_topic:order-events",
        "kind": "kafka_topic",
        "name": "order-events"
      }
    ]
  },
  "impacted_repos": [
    {
      "repo": "fulfillment",
      "distance": 1,
      "files": ["main.go"],
      "boundaries": ["order-events"],
      "risk": "high"
    },
    {
      "repo": "inventory-service",
      "distance": 1,
      "files": ["app/messaging.py"],
      "boundaries": ["order-events", "orders.queue"],
      "risk": "high"
    },
    {
      "repo": "order-service",
      "distance": 0,
      "risk": "high"
    }
  ],
  "summary": "Change in order-service (diff) touches 1 file(s): src/main/java/com/example/orders/OrderEvents.java. Touched boundaries: kafka_topic: order-events. Downstream impact reaches fulfillment, inventory-service. High-risk repos: fulfillment, inventory-service."
}
```

## Diagram export

`impact-diff` and `impact` can export the affected subgraph as a Mermaid flowchart or a single static HTML file. Nodes are grouped by repository, shared contracts sit in a `shared` subgraph, and edges are labelled `HTTP`, `Kafka topic`, `SQL table`, `K8s`, and similar kinds. Diagrams keep the same readability limits as the rest of CrossGraph: `--max-items` (default 25) and `--token-budget` (default 4000). When items are omitted, the Mermaid output includes a `truncated` note.

```bash
uv run crossgraph impact-diff \
  --repo order-service \
  --changed-file src/main/java/com/example/orders/OrderEvents.java \
  --format mermaid \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo

uv run crossgraph impact-diff \
  --repo order-service \
  --diff /tmp/order-events.diff \
  --format html \
  --output /tmp/order-events-impact.html \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo

uv run crossgraph impact order-events --format mermaid \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

The HTML file is self-contained: diagram, affected-item table, and edge confidence / evidence. It loads the Mermaid renderer from the jsDelivr CDN (`https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js`), so the flowchart needs network access; the tables and Mermaid source remain readable offline.

Rendered sample from the bundled demo workspace (`--max-items 16`) after changing `OrderEvents.java`:

```mermaid
flowchart LR
  subgraph order_service_fb172fc8["order-service"]
    file_order_service_src_main_java_com_example_ord_80a1b8cf["OrderEvents.java"]
    file_order_service_src_main_java_com_example_ord_d6c60036["OrderNotifications.java"]
  end
  subgraph fulfillment_2e5cc63e["fulfillment"]
    http_endpoint_fulfillment_ANY__ready_13297648["ANY /ready (http_endpoint)"]
    http_client_call_fulfillment_18697cadd050_906a75c8["GET /api/inventory/sku-1 (http_client_call)"]
    http_endpoint_fulfillment_GET__health_e8a7c1be["GET /health (http_endpoint)"]
    http_endpoint_fulfillment_POST__fulfill_2aaed767["POST /fulfill (http_endpoint)"]
    file_fulfillment_main_go_65ea6cb9["main.go"]
  end
  subgraph inventory_service_cdb349b4["inventory-service"]
    http_endpoint_inventory_service_GET__api_invento_fa067c83["GET /api/inventory/{} (http_endpoint)"]
    file_inventory_service_app_messaging_py_052bcbd1["messaging.py"]
  end
  subgraph shared_d18aac96["shared"]
    kafka_topic_order_events_0fdc4868["order-events (kafka_topic)"]
    rabbitmq_queue_orders_queue_3b4a7cff["orders.queue (rabbitmq_queue)"]
  end
  http_client_call_fulfillment_18697cadd050_906a75c8 -->|HTTP| http_endpoint_inventory_service_GET__api_invento_fa067c83
  file_inventory_service_app_messaging_py_052bcbd1 -->|Kafka topic| kafka_topic_order_events_0fdc4868
  file_fulfillment_main_go_65ea6cb9 -->|Kafka topic| kafka_topic_order_events_0fdc4868
  file_order_service_src_main_java_com_example_ord_80a1b8cf -->|Kafka topic| kafka_topic_order_events_0fdc4868
  file_inventory_service_app_messaging_py_052bcbd1 -->|RabbitMQ| rabbitmq_queue_orders_queue_3b4a7cff
  file_order_service_src_main_java_com_example_ord_d6c60036 -->|RabbitMQ| rabbitmq_queue_orders_queue_3b4a7cff
```

MCP clients can pass `format: "mermaid"` or `format: "html"` to `blast_radius` and `impact_of_diff`, or call `export_diagram` with either `name_or_id` or the impact-diff arguments.

## How it works

1. **Scan** reads `crossgraph.yaml` (or discovers Git repos) and walks each repository. Later scans are incremental.
2. **Extract** uses tree-sitter plus framework, SQL, messaging, RPC, OpenAPI, migration, infrastructure, workflow, artifact, contract, and datastore extractors.
3. **Link** connects clients to servers, producers to consumers, and shared contracts across repositories. Each cross-repo edge stores a matching `rule`, a `confidence` score, and source `evidence` (file path and line on each side when available).
4. **Store** persists the graph in SQLite (default) or PostgreSQL. Opening an older database adds the edge evidence columns automatically.
5. **Serve** exposes CLI commands and MCP tools over stdio or Streamable HTTP.

Supported languages, frameworks, node kinds, and config keys: [docs/configuration.md](docs/configuration.md).

## MCP tools

| Tool | Purpose |
| --- | --- |
| `list_repos` | Indexed repositories and counts |
| `search_symbols` | Search symbols and related nodes |
| `get_symbol_context` | Node, file, neighbors, and edges |
| `list_boundaries` | HTTP, SQL, messaging, RPC, workflow, artifact, schema, and datastore boundaries |
| `trace_cross_repo` | Cross-repo hops from a node |
| `blast_radius` | Downstream / upstream impact across repos; `format=mermaid\|html` exports a diagram |
| `impact_of_diff` | Blast radius of a git diff, changed files, or git ref; `format=mermaid\|html` exports a diagram |
| `export_diagram` | Mermaid or HTML export of a node blast radius or an impact-diff subgraph |
| `find_orphan_boundaries` | Dangling topics, unresolved clients, unused datastores, unimplemented tasks, unused schemas |
| `explain_flow` | End-to-end hops, Mermaid diagram, and narrative |

MCP tool results are compact and token-budgeted (default 4000 estimated tokens). Pass `token_budget` to raise or lower the limit. Truncated responses set `truncated: true` and include `omitted` counts plus a `hint` for retrieving more. Cross-repo edges include `confidence`, `rule`, and summarized `evidence` by default; pass `include_evidence=true` on `get_symbol_context`, `list_boundaries`, `trace_cross_repo`, `blast_radius`, and `explain_flow` for the full file/line evidence list. CLI commands still print the full query JSON, including complete evidence. Response-shape details: [CHANGELOG.md](CHANGELOG.md).

## GitHub Action

Add a workflow that comments pull requests with the `impact-diff` blast radius. The action lives at the repository root, so consumers reference it as `naxx-cz/crossgraph@v0`:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- uses: naxx-cz/crossgraph@v0
  with:
    token-budget: "4000"
    max-items: "25"
    comment-mode: update
    # diagram: "true"
    # extra-repos: |
    #   inventory-service=../inventory-service
    # graph: .crossgraph/graph.db
    # fail-on: high
```

The action installs CrossGraph with uv from PyPI and pins the version packaged with the action ref. That is faster on GitHub-hosted runners than pulling `ghcr.io/naxx-cz/crossgraph`. It writes one sticky Markdown comment and the same report to the job summary. Set `diagram: "true"` to append a Mermaid flowchart of the affected subgraph; the default is off so comments stay compact and within GitHub's 65,536-character comment limit. Use `on: pull_request` for forks: the token is read-only, so the comment is skipped and the job summary still contains the report. Do not combine `pull_request_target` with a checkout of untrusted fork code. Full inputs, fork guidance, and a sample workflow: [docs/github-action.md](docs/github-action.md) and [examples/github-action.yml](examples/github-action.yml).

Sample comment from the bundled `tests/fixtures/multi-repo` workspace after a fixture diff that renames the Kafka topic in `OrderEvents.java`, edits `OrderController.create`, and adds a `status` column to `V1__orders.sql`. Links point at those fixture files on `main`:

```markdown
<!-- crossgraph-blast-radius -->
## CrossGraph blast radius

Change in order-service (diff) touches 3 file(s): src/main/java/com/example/orders/OrderEvents.java, src/main/java/com/example/orders/OrderController.java, src/main/resources/db/migration/V1__orders.sql. Touched boundaries: db_table: inventory, orders; http_client_call: GET /api/orders, GET /api/orders/{}, POST /api/orders; http_endpoint: GET /api/orders, GET /api/orders/{}, POST /api/orders; kafka_topic: order-events. Downstream impact reaches frontend, fulfillment, inventory-service. High-risk repos: fulfillment, inventory-service.

Origin repository: `order-service`
Changed files: `src/main/java/com/example/orders/OrderEvents.java`, `src/main/java/com/example/orders/OrderController.java`, `src/main/resources/db/migration/V1__orders.sql`
High-risk repositories: `fulfillment`, `inventory-service`

### Affected boundaries

#### HTTP endpoints
- `POST /api/orders` — confidence 0.96 — rule `http_method_path_exact`
  - `frontend`: [`src/api/orders.ts:15`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L15); [`src/api/orders.ts:14`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L14)
  - `order-service`: [`src/main/java/com/example/orders/OrderController.java:25`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderController.java#L25)
- `GET /api/orders` — confidence 0.96 — rule `http_method_path_exact`
  - `frontend`: [`src/api/orders.ts:10`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L10); [`src/api/orders.ts:9`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L9)
  - `order-service`: [`src/main/java/com/example/orders/OrderController.java:20`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderController.java#L20)
- `GET /api/orders/{}` — confidence 0.96 — rule `http_method_path_exact`
  - `frontend`: [`src/api/orders.ts:20`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L20); [`src/api/orders.ts:19`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L19)
  - `order-service`: [`src/main/java/com/example/orders/OrderController.java:30`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderController.java#L30)

#### HTTP client calls
- `GET /api/orders/{}` — confidence 0.96 — rule `http_method_path_exact`
  - `frontend`: [`src/api/orders.ts:20`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L20)
  - `order-service`: [`src/main/java/com/example/orders/OrderController.java:30`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderController.java#L30)
- `POST /api/orders` — confidence 0.96 — rule `http_method_path_exact`
  - `frontend`: [`src/api/orders.ts:15`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L15)
  - `order-service`: [`src/main/java/com/example/orders/OrderController.java:25`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderController.java#L25)
- `GET /api/orders` — confidence 0.96 — rule `http_method_path_exact`
  - `frontend`: [`src/api/orders.ts:10`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/frontend/src/api/orders.ts#L10)
  - `order-service`: [`src/main/java/com/example/orders/OrderController.java:20`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderController.java#L20)

#### Kafka topics
- `order-events` — confidence 0.92 — rule `kafka_topic_name`
  - `fulfillment`: [`main.go:28`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/fulfillment/main.go#L28)
  - `inventory-service`: [`app/messaging.py:11`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/inventory-service/app/messaging.py#L11)
  - `order-service`: [`src/main/java/com/example/orders/OrderEvents.java:15`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderEvents.java#L15)

#### SQL tables
- `inventory` — confidence 0.93 — rule `sql_table_define`
  - `inventory-service`: [`app/main.py:14`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/inventory-service/app/main.py#L14); [`app/main.py:29`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/inventory-service/app/main.py#L29); [`migrations/001_inventory.sql:1`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/inventory-service/migrations/001_inventory.sql#L1)
  - `order-service`: [`src/main/resources/db/migration/V1__orders.sql:1`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/resources/db/migration/V1__orders.sql#L1)
- `orders` — confidence 0.93 — rule `sql_table_define`
  - `inventory-service`: [`app/main.py:18`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/inventory-service/app/main.py#L18)
  - `order-service`: [`src/main/resources/db/migration/V1__orders.sql:1`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/resources/db/migration/V1__orders.sql#L1); [`src/main/java/com/example/orders/OrderRepository.java:8`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderRepository.java#L8); [`src/main/java/com/example/orders/OrderRepository.java:11`](https://github.com/naxx-cz/crossgraph/blob/main/tests/fixtures/multi-repo/order-service/src/main/java/com/example/orders/OrderRepository.java#L11)

### Impact by repository

#### `order-service` (high, origin)
- Boundaries: `GET /api/inventory/{}`, `GET /api/orders`, `GET /api/orders/{}`, `POST /api/orders`, `inventory`, `order-events`, `orders`, `orders.exchange` (1 more)
- Files: `src/main/java/com/example/orders/InventoryClient.java`, `src/main/java/com/example/orders/Order.java`, `src/main/java/com/example/orders/OrderController.java`, `src/main/java/com/example/orders/OrderEvents.java`, `src/main/java/com/example/orders/OrderNotifications.java`, `src/main/java/com/example/orders/OrderRepository.java`, `src/main/resources/db/migration/V1__orders.sql`

#### `fulfillment` (high, hop 1)
- Boundaries: `ANY /ready`, `GET /api/inventory/sku-1`, `GET /health`, `POST /fulfill`, `order-events`
- Files: `main.go`

#### `inventory-service` (high, hop 1)
- Boundaries: `GET /api/inventory/{}`, `POST /api/inventory/{}`, `inventory`, `order-events`, `orders`, `orders.queue`
- Files: `app/main.py`, `app/messaging.py`, `app/models.py`, `migrations/001_inventory.sql`

#### `frontend` (medium, hop 1)
- Boundaries: `GET /api/orders`, `GET /api/orders/{}`, `POST /api/orders`
- Files: `src/api/orders.ts`

_Generated by CrossGraph impact-diff. Token budget: 4000._
```

Client configs for Cursor, Claude, and Kubernetes harnesses: [docs/mcp-clients.md](docs/mcp-clients.md).

Streamable HTTP also serves `GET /health`, `GET /ready`, `POST /reindex`, `POST /import-scip`, `POST /webhooks/git`, a read-only JSON API under `/api`, and a read-only web UI at `/ui`. See [docs/http-api.md](docs/http-api.md) and [docs/web-ui.md](docs/web-ui.md).

## Web UI

After a scan, start the HTTP server and open `/ui` to see configured repositories and browse the dependency graph:

```bash
uv run crossgraph scan \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo

uv run crossgraph serve --transport http \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

Then visit [http://127.0.0.1:8000/ui](http://127.0.0.1:8000/ui). Pass `--no-ui` to disable the pages. When `CROSSGRAPH_API_TOKEN` is set, sign in at `/ui/login`.

![CrossGraph UI showing the fixture repositories and dependency graph](docs/ui-overview.png)

```bash
export CROSSGRAPH_API_TOKEN=replace-me
uv run crossgraph serve --transport http --host 0.0.0.0 --port 8080
```

`/mcp`, `/api`, and `/ui` then require the token. Browsers sign in at `/ui/login`. Loopback binds can omit the token. A non-loopback bind without a token refuses to start unless you pass `--allow-unauthenticated`. stdio MCP is unchanged.

CLI default port remains `8000`. Docker, Compose, and `deploy/kubernetes/` use `8080`.

## Kubernetes

```bash
docker build -t crossgraph:0.2.0 .
kubectl apply -k deploy/kubernetes
```

Agents reach `http://crossgraph.crossgraph.svc.cluster.local:8080/mcp`. See [deploy/kubernetes/README.md](deploy/kubernetes/README.md).

## Documentation

| Guide | Contents |
| --- | --- |
| [docs/getting-started.md](docs/getting-started.md) | Install, `crossgraph.yaml`, first scan, SCIP import |
| [docs/configuration.md](docs/configuration.md) | Schema, env vars, SQLite vs PostgreSQL, supported stacks |
| [docs/mcp-clients.md](docs/mcp-clients.md) | Cursor, Claude, Kubernetes agent harness |
| [docs/github-action.md](docs/github-action.md) | Pull request blast-radius comments |
| [docs/http-api.md](docs/http-api.md) | Read-only JSON API for repos, graph browsing, search, and blast radius |
| [docs/web-ui.md](docs/web-ui.md) | Read-only web UI for repositories, graph browsing, search, and blast radius |
| [CHANGELOG.md](CHANGELOG.md) | MCP response-shape changes and release notes |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Conventional Commit titles, check scripts, and the release flow |
| [AGENTS.md](AGENTS.md) | When coding agents should run checks, open pull requests, and verify releases |
| [SECURITY.md](SECURITY.md) | How to report a vulnerability |
| [docs/security-scanning.md](docs/security-scanning.md) | CodeQL, dependency, secret, container, and Scorecard scans |
| [docs/docker-and-kubernetes.md](docs/docker-and-kubernetes.md) | Docker, Compose, Kubernetes, webhooks, troubleshooting |

## Development

```bash
uv sync --extra dev
bash scripts/lint.sh
bash scripts/test.sh
bash scripts/check-all.sh
```

`scripts/check-all.sh` is the pre-PR bundle: lint, unit tests, PostgreSQL tests, package smoke, Docker smoke, the GitHub Action fixture, and a dependency vulnerability scan. Individual scripts live in [`scripts/`](scripts/README.md). After a release, run `bash scripts/verify-release.sh X.Y.Z`.

Pull request titles must follow [Conventional Commits](https://www.conventionalcommits.org/) because squash merges use the title as the commit on `main`. Examples: `feat: add Helm extractor`, `fix: correct orphan detection`, `ci: add release-please`. Details: [CONTRIBUTING.md](CONTRIBUTING.md). Agent workflow: [AGENTS.md](AGENTS.md).

## Releases

release-please watches `main` and keeps one release pull request up to date. That pull request bumps `pyproject.toml`, `src/crossgraph/__init__.py`, `uv.lock`, and `server.json`, and writes `CHANGELOG.md` from Conventional Commits since the last `vX.Y.Z` tag.

Merge the release pull request when you want to ship. release-please then creates the `vX.Y.Z` tag and GitHub release. The release-please workflow dispatches the existing publish workflows so GHCR, PyPI, and the MCP Registry still publish automatically. Those publishes stay in `ci.yml`, `publish-pypi.yml`, and `publish-mcp.yml`, which keeps PyPI Trusted Publishing bound to `publish-pypi.yml` and the `pypi` environment. No personal access token is required.

The repository must allow GitHub Actions to create pull requests (`Settings` → `Actions` → `General` → `Workflow permissions`). Release pull requests opened with `GITHUB_TOKEN` may show an approval banner before CI runs; approve those workflows so the version bump is tested before merge.

You can still publish by hand: create a GitHub release with tag `vX.Y.Z` after the version fields match that tag. Tag pushes and `release: published` continue to trigger the same GHCR, PyPI, and MCP Registry workflows.

`feat:` bumps the minor version, `fix:` bumps the patch version, and `feat!:` or a `BREAKING CHANGE:` footer bumps the major version. `docs:` and `ci:` commits do not open a release by themselves.

## Security

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md). Scan coverage is listed in [docs/security-scanning.md](docs/security-scanning.md).

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/naxx-cz/crossgraph/badge)](https://scorecard.dev/viewer/?uri=github.com/naxx-cz/crossgraph)

## Glama

[![naxx-cz/crossgraph MCP server](https://glama.ai/mcp/servers/naxx-cz/crossgraph/badges/score.svg)](https://glama.ai/mcp/servers/naxx-cz/crossgraph)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-naxx-cz-crossgraph-211b156d/badge.svg)](https://www.tensorblock.co/mcp/servers/github-naxx-cz-crossgraph-211b156d)


## License

MIT

<!-- mcp-name: io.github.naxx-cz/crossgraph -->
