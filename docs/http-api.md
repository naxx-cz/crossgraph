# Read-only JSON API

When `crossgraph serve` uses an HTTP transport, CrossGraph also serves a small read-only JSON API. The web UI uses the same routes. There are no write endpoints in this API: scanning stays on the CLI, `POST /reindex`, and git webhooks.

Authentication matches `/mcp`. If `CROSSGRAPH_API_TOKEN` (or `auth.api_tokens`) is set, every `/api` route requires `Authorization: Bearer <token>` or the HttpOnly UI cookie set by `/ui/login`. `GET /health` and `GET /ready` stay open for probes. The browser UI is documented in [web-ui.md](web-ui.md).

## Catalog

`GET /api` returns the route list.

## Repositories

`GET /api/repos` lists configured and indexed repositories.

Each item includes:

- `name`, `path`
- `configured`, `indexed`
- `last_commit_sha`, `last_scanned_at`
- `file_count`, `symbol_count`, `node_count`, `edge_count`
- `languages`, `frameworks`, `technologies`
- `boundary_kinds` such as `http_endpoint`, `kafka_topic`, `db_table`

`GET /api/repos/{name}` adds that repository's boundary nodes and their cross-repo links, plus a boundary-level drill-down graph.

## Dependency graph

`GET /api/graph` returns a repository-level graph built from boundary edges (HTTP, Kafka, SQL, RabbitMQ, artifacts, Kubernetes, and the other indexed kinds). Nodes are repositories. Edges aggregate cross-repo links and include `kinds`, `labels`, `edge_count`, `confidence`, and sample `boundaries`.

`GET /api/graph?repo=order-service` drills down to that repository's endpoints, topics, tables, and the nodes they link to in other repositories.

## Search and node detail

`GET /api/search?q=OrderController` searches symbols and related nodes. Optional filters: `kind`, `repo`, `limit`.

`GET /api/nodes/{id}` returns the node, its file, and incoming / outgoing edges. Cross-repo edges include `confidence`, `rule`, and `evidence`. Node IDs may contain `/` and `:`; encode the path segment, for example `/api/nodes/http_endpoint:order-service:GET:/api/orders`.

## Blast radius

`GET /api/blast-radius?id=order-events` returns the same JSON payload as the `blast_radius` query. Optional parameters:

| Parameter | Default | Meaning |
| --- | --- | --- |
| `id` | required | Node id or name |
| `depth` | `5` | Traversal depth |
| `format` | `json` | `json`, `mermaid`, or `html` |
| `max_items` | `25` | Diagram truncation limit for Mermaid / HTML |

`format=html` returns `text/html` rendered by the existing blast-radius HTML exporter.

## Examples

```bash
uv run crossgraph scan \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo

uv run crossgraph serve --transport http \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo

curl -sS http://127.0.0.1:8000/api/repos
curl -sS http://127.0.0.1:8000/api/graph
curl -sS 'http://127.0.0.1:8000/api/graph?repo=order-service'
curl -sS 'http://127.0.0.1:8000/api/search?q=order-events'
curl -sS 'http://127.0.0.1:8000/api/blast-radius?id=order-events'
```

When a token is configured:

```bash
curl -sS http://127.0.0.1:8000/api/repos \
  -H "Authorization: Bearer $CROSSGRAPH_API_TOKEN"
```
