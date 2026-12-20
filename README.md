# CrossGraph

CrossGraph is an open-source multi-repo code and system graph engine with an MCP server for AI coding agents and Kubernetes agent harnesses.

It indexes many repositories into one graph: source symbols, HTTP APIs, OpenAPI / Swagger contracts, SQL tables, schema migrations, Kafka, RabbitMQ, NATS, SQS / SNS, gRPC, GraphQL, Kubernetes / Helm / Compose wiring, BPMN / DMN workflows, published library artifacts, SOAP / WSDL / XSD, Avro / JSON Schema, Redis, MongoDB, Elasticsearch, S3, and optional compiler-grade SCIP symbols. Agents can search, trace cross-repo calls, and compute blast radius before changing code.

## Quick start

### Local uv in 60 seconds

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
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

## How it works

1. **Scan** reads `crossgraph.yaml` (or discovers Git repos) and walks each repository. Later scans are incremental.
2. **Extract** uses tree-sitter plus framework, SQL, messaging, RPC, OpenAPI, migration, infrastructure, workflow, artifact, contract, and datastore extractors.
3. **Link** connects clients to servers, producers to consumers, and shared contracts across repositories.
4. **Store** persists the graph in SQLite (default) or PostgreSQL.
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

Client configs for Cursor, Claude, and Kubernetes harnesses: [docs/mcp-clients.md](docs/mcp-clients.md).

Streamable HTTP also serves `GET /health`, `GET /ready`, `POST /reindex`, `POST /import-scip`, and `POST /webhooks/git`.

```bash
uv run crossgraph serve --transport http --host 0.0.0.0 --port 8080
```

CLI default port remains `8000`. Docker, Compose, and `deploy/kubernetes/` use `8080`.

## Kubernetes

```bash
docker build -t crossgraph:0.1.0 .
kubectl apply -k deploy/kubernetes
```

Agents reach `http://crossgraph.crossgraph.svc.cluster.local:8080/mcp`. See [deploy/kubernetes/README.md](deploy/kubernetes/README.md).

## Documentation

| Guide | Contents |
| --- | --- |
| [docs/getting-started.md](docs/getting-started.md) | Install, `crossgraph.yaml`, first scan, SCIP import |
| [docs/configuration.md](docs/configuration.md) | Schema, env vars, SQLite vs PostgreSQL, supported stacks |
| [docs/mcp-clients.md](docs/mcp-clients.md) | Cursor, Claude, Kubernetes agent harness |
| [docs/docker-and-kubernetes.md](docs/docker-and-kubernetes.md) | Docker, Compose, Kubernetes, webhooks, troubleshooting |

## Development

```bash
uv sync --extra dev
uv run ruff check
uv run pytest
```

## License

MIT
