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

MCP endpoint: `http://localhost:8080/mcp`. Details: [docs/docker-and-kubernetes.md](docs/docker-and-kubernetes.md).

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
| `blast_radius` | Downstream / upstream impact across repos |
| `impact_of_diff` | Blast radius of a git diff, changed files, or git ref |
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
    # extra-repos: |
    #   inventory-service=../inventory-service
    # graph: .crossgraph/graph.db
    # fail-on: high
```

The action installs CrossGraph with uv from PyPI and pins the version packaged with the action ref. That is faster on GitHub-hosted runners than pulling `ghcr.io/naxx-cz/crossgraph`. It writes one sticky Markdown comment and the same report to the job summary. Use `on: pull_request` for forks: the token is read-only, so the comment is skipped and the job summary still contains the report. Do not combine `pull_request_target` with a checkout of untrusted fork code. Full inputs, fork guidance, and a sample workflow: [docs/github-action.md](docs/github-action.md) and [examples/github-action.yml](examples/github-action.yml).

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

Streamable HTTP also serves `GET /health`, `GET /ready`, `POST /reindex`, `POST /import-scip`, and `POST /webhooks/git`.

```bash
uv run crossgraph serve --transport http --host 0.0.0.0 --port 8080
```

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
| [CHANGELOG.md](CHANGELOG.md) | MCP response-shape changes and release notes |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Conventional Commit titles and the release flow |
| [docs/docker-and-kubernetes.md](docs/docker-and-kubernetes.md) | Docker, Compose, Kubernetes, webhooks, troubleshooting |

## Development

```bash
uv sync --extra dev
uv run ruff check
uv run pytest
```

Pull request titles must follow [Conventional Commits](https://www.conventionalcommits.org/) because squash merges use the title as the commit on `main`. Examples: `feat: add Helm extractor`, `fix: correct orphan detection`, `ci: add release-please`. Details: [CONTRIBUTING.md](CONTRIBUTING.md).

## Releases

release-please watches `main` and keeps one release pull request up to date. That pull request bumps `pyproject.toml`, `src/crossgraph/__init__.py`, `uv.lock`, and `server.json`, and writes `CHANGELOG.md` from Conventional Commits since the last `vX.Y.Z` tag.

Merge the release pull request when you want to ship. release-please then creates the `vX.Y.Z` tag and GitHub release. The release-please workflow dispatches the existing publish workflows so GHCR, PyPI, and the MCP Registry still publish automatically. Those publishes stay in `ci.yml`, `publish-pypi.yml`, and `publish-mcp.yml`, which keeps PyPI Trusted Publishing bound to `publish-pypi.yml` and the `pypi` environment. No personal access token is required.

The repository must allow GitHub Actions to create pull requests (`Settings` → `Actions` → `General` → `Workflow permissions`). Release pull requests opened with `GITHUB_TOKEN` may show an approval banner before CI runs; approve those workflows so the version bump is tested before merge.

You can still publish by hand: create a GitHub release with tag `vX.Y.Z` after the version fields match that tag. Tag pushes and `release: published` continue to trigger the same GHCR, PyPI, and MCP Registry workflows.

`feat:` bumps the minor version, `fix:` bumps the patch version, and `feat!:` or a `BREAKING CHANGE:` footer bumps the major version. `docs:` and `ci:` commits do not open a release by themselves.

## Glama

[![naxx-cz/crossgraph MCP server](https://glama.ai/mcp/servers/naxx-cz/crossgraph/badges/score.svg)](https://glama.ai/mcp/servers/naxx-cz/crossgraph)

## License

MIT

<!-- mcp-name: io.github.naxx-cz/crossgraph -->
