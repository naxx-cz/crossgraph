# MCP clients

CrossGraph speaks Model Context Protocol over stdio or Streamable HTTP.

| Mode | How to start | Endpoint |
| --- | --- | --- |
| stdio | `crossgraph serve --transport stdio` | process stdin/stdout |
| Streamable HTTP | `crossgraph serve --transport http --host 0.0.0.0 --port 8080` | `http://<host>:8080/mcp` |

CLI defaults remain `--transport stdio`, `--host 127.0.0.1`, and `--port 8000`. Docker, Compose, and the Kubernetes manifests use port `8080`.

Scan the workspace before connecting a client, otherwise tools return an empty graph.

## Cursor

### stdio

Create `.cursor/mcp.json` in the workspace Cursor has opened (the directory that contains `crossgraph.yaml`):

```json
{
  "mcpServers": {
    "crossgraph": {
      "command": "uvx",
      "args": ["crossgraph", "serve", "--transport", "stdio", "--workspace", "/absolute/path/to/workspace"]
    }
  }
}
```

From a git checkout:

```json
{
  "mcpServers": {
    "crossgraph": {
      "command": "uv",
      "args": ["run", "crossgraph", "serve", "--transport", "stdio"],
      "cwd": "/absolute/path/to/workspace"
    }
  }
}
```

If CrossGraph is installed on `PATH`:

```json
{
  "mcpServers": {
    "crossgraph": {
      "command": "crossgraph",
      "args": ["serve", "--transport", "stdio", "--workspace", "/absolute/path/to/workspace"]
    }
  }
}
```

### Streamable HTTP

Start the server, then point Cursor at `/mcp`. Loopback binds can omit a token. Any other bind needs `CROSSGRAPH_API_TOKEN`:

```bash
export CROSSGRAPH_API_TOKEN=replace-me
uv run crossgraph serve --transport http --host 127.0.0.1 --port 8080
```

```json
{
  "mcpServers": {
    "crossgraph": {
      "url": "http://localhost:8080/mcp",
      "headers": {
        "Authorization": "Bearer replace-me"
      }
    }
  }
}
```

Docker Compose publishes the same URL after `docker compose up --build`.

## Claude Code / Claude Desktop

Claude Desktop `claude_desktop_config.json` (stdio):

```json
{
  "mcpServers": {
    "crossgraph": {
      "command": "uvx",
      "args": ["crossgraph", "serve", "--transport", "stdio", "--workspace", "/absolute/path/to/workspace"]
    }
  }
}
```

Claude Desktop / Claude Code Streamable HTTP:

```json
{
  "mcpServers": {
    "crossgraph": {
      "type": "http",
      "url": "http://localhost:8080/mcp"
    }
  }
}
```

Claude Code CLI:

```bash
claude mcp add crossgraph -- uvx crossgraph serve --transport stdio --workspace /absolute/path/to/workspace
claude mcp add --transport http crossgraph http://localhost:8080/mcp
```

## Custom Kubernetes AI-agent harness

Deploy the manifests in `deploy/kubernetes/`, then configure the agent MCP client with Streamable HTTP:

```text
http://crossgraph.crossgraph.svc.cluster.local:8080/mcp
```

Example client config:

```json
{
  "mcpServers": {
    "crossgraph": {
      "url": "http://crossgraph.crossgraph.svc.cluster.local:8080/mcp",
      "headers": {
        "Authorization": "Bearer ${CROSSGRAPH_API_TOKEN}"
      }
    }
  }
}
```

The Service is ClusterIP on port 8080. Agents outside the `crossgraph` namespace must use the DNS name above. Confirm the server is up with `GET /health` (`{"status": "ok"}`) and `GET /ready`.

### Recommended system prompt snippet

```text
You have CrossGraph, a multi-repo code and system graph.

Before changing an API, schema, topic, table, workflow, or shared library:
1. Call impact_of_diff with the repository name and either a unified diff, changed_files, or git_ref.
2. Call blast_radius or trace_cross_repo on the contract, endpoint, topic, or symbol you are about to edit. Pass format=mermaid when you need a repository-grouped diagram of the affected subgraph.
3. Call explain_flow when you need the ordered hops, Mermaid diagram, and narrative for a path such as "POST /orders".
4. Call find_orphan_boundaries when a change might leave a producer without a consumer, a client without a handler, or a schema without users.

Prefer these tools over guessing callers from a single repository. Treat high-risk impacted_repos (contracts, schemas, topics, tables, BPMN, artifacts) as requiring a compatibility check.

MCP results are compact and token-budgeted (default 4000). If truncated is true, raise token_budget or narrow the query using the hint in the response.
```

## Token budget

Every MCP tool accepts optional `token_budget` (default `4000`, or `CROSSGRAPH_MCP_TOKEN_BUDGET`). Values are clamped to 256–32000. Token counts are estimated as JSON character length divided by 4.

Each response includes `token_budget`, `estimated_tokens`, and `truncated`. When `truncated` is true, `omitted` reports how many items were left out and `hint` says to raise `token_budget`, lower depth, or narrow `repo` / `kind` / start-target filters. Full `counts` and `summary` fields are kept so agents still see the overall picture.

`list_repos`, `search_symbols`, and `list_boundaries` return `{items, total, ...}` rather than a bare array. See [CHANGELOG.md](../CHANGELOG.md) for the other shape changes.

### Example tool calls and responses

`impact_of_diff`:

```json
{
  "name": "impact_of_diff",
  "arguments": {
    "repo": "order-service",
    "changed_files": ["src/main/java/com/example/orders/OrderEvents.java"],
    "max_depth": 3,
    "token_budget": 4000
  }
}
```

The result includes `changed_files`, `touched_nodes`, `touched_boundaries`, `impacted_repos` (each with `files`, `boundaries`, `edge_types`, hop `distance`, and `risk`), `recommended_checks`, a one-paragraph `summary`, and budget fields. `impacted_repos` lists the origin repo first, then downstream repos by risk and hop distance. `risk` is `high` for contracts, schemas, topics, tables, BPMN, and artifacts; `medium` for HTTP, gRPC, cache, storage, Kubernetes, and infra; `low` for internal-only changes. Pass `"format": "mermaid"` or `"format": "html"` to return a diagram of the affected subgraph instead of the compact JSON lists.

`trace_cross_repo`:

```json
{
  "name": "trace_cross_repo",
  "arguments": { "name_or_id": "order-events", "depth": 6 }
}
```

Returns compact `start`, `repos`, `nodes`, `edges`, and `hops`. Hop `src` / `dst` values are node ids that refer to `nodes`.

`blast_radius`:

```json
{
  "name": "blast_radius",
  "arguments": { "name_or_id": "orders", "depth": 5 }
}
```

Returns compact `start`, `depth`, `affected_repos`, `nodes`, and `edges`. Nodes are listed once; group them by `repo` or `kind` if needed. Pass `"format": "mermaid"` or `"format": "html"` to export the subgraph around that node. `export_diagram` accepts the same node or impact-diff arguments and defaults to Mermaid.

`explain_flow`:

```json
{
  "name": "explain_flow",
  "arguments": {
    "start": "POST /orders",
    "direction": "downstream",
    "max_depth": 5
  }
}
```

Returns compact `hops`, `repos_involved`, a short `summary`, and a `flowchart LR` `mermaid` diagram. Pass `target` to switch to shortest-path mode. Raise `token_budget` to 8000 or more to also receive the step-by-step `narrative`.

`find_orphan_boundaries`:

```json
{
  "name": "find_orphan_boundaries",
  "arguments": {
    "kinds": ["topic", "http_endpoint"]
  }
}
```

Returns `counts`, `total`, `summary`, and the buckets `unconsumed_producers`, `missing_producers`, `uncalled_endpoints`, `unresolved_clients`, `unused_tables_or_datastores`, `unimplemented_workflow_tasks`, and `unused_schemas`. Each item includes `name`, `kind`, `repo`, `file`, `line`, and `reason`.

Other tools: `list_repos`, `search_symbols`, `get_symbol_context`, `list_boundaries`, `export_diagram`.

## HTTP routes next to MCP

These are plain HTTP routes on the same Streamable HTTP server, not MCP tools:

| Route | Purpose |
| --- | --- |
| `GET /health` | Liveness: `{"status": "ok"}` |
| `GET /ready` | Readiness: `{"status": "ready", "repos": <n>}` |
| `POST /reindex` | Incremental scan; optional JSON `{"repos": ["order-service"], "full": false}` |
| `POST /import-scip` | Import SCIP indexes |
| `POST /webhooks/git` | GitHub / GitLab push hook |

`/mcp` requires `Authorization: Bearer <token>` when `CROSSGRAPH_API_TOKEN` is set. `/health` and `/ready` stay open. See [docker-and-kubernetes.md](docker-and-kubernetes.md) for webhook headers.
