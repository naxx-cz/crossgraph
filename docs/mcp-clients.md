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

Start the server, then point Cursor at `/mcp`:

```bash
uv run crossgraph serve --transport http --host 127.0.0.1 --port 8080
```

```json
{
  "mcpServers": {
    "crossgraph": {
      "url": "http://localhost:8080/mcp"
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
      "command": "uv",
      "args": ["run", "crossgraph", "serve", "--transport", "stdio"],
      "cwd": "/absolute/path/to/workspace"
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
claude mcp add crossgraph -- uv run crossgraph serve --transport stdio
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
      "url": "http://crossgraph.crossgraph.svc.cluster.local:8080/mcp"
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
2. Call blast_radius or trace_cross_repo on the contract, endpoint, topic, or symbol you are about to edit.
3. Call explain_flow when you need the ordered hops, Mermaid diagram, and narrative for a path such as "POST /orders".
4. Call find_orphan_boundaries when a change might leave a producer without a consumer, a client without a handler, or a schema without users.

Prefer these tools over guessing callers from a single repository. Treat high-risk impacted_repos (contracts, schemas, topics, tables, BPMN, artifacts) as requiring a compatibility check.
```

### Example tool calls and responses

`impact_of_diff`:

```json
{
  "name": "impact_of_diff",
  "arguments": {
    "repo": "order-service",
    "changed_files": ["src/main/java/com/example/orders/OrderEvents.java"],
    "max_depth": 3
  }
}
```

The result includes `changed_files`, `touched_nodes`, `touched_boundaries`, `impacted_repos` (each with `files`, `boundaries`, `edge_types`, hop `distance`, and `risk`), `recommended_checks`, and a one-paragraph `summary`. `risk` is `high` for contracts, schemas, topics, tables, BPMN, and artifacts; `medium` for HTTP, gRPC, cache, storage, Kubernetes, and infra; `low` for internal-only changes.

`trace_cross_repo`:

```json
{
  "name": "trace_cross_repo",
  "arguments": { "name_or_id": "order-events", "depth": 6 }
}
```

Returns `start`, `repos`, `nodes`, `edges`, and `hops`.

`blast_radius`:

```json
{
  "name": "blast_radius",
  "arguments": { "name_or_id": "orders", "depth": 5 }
}
```

Returns `start`, `depth`, `affected_repos`, `nodes`, `edges`, `by_repo`, and `by_kind`.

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

Returns `hops`, `repos_involved`, a `flowchart LR` `mermaid` diagram, and a plain-text `narrative`. Pass `target` to switch to shortest-path mode.

`find_orphan_boundaries`:

```json
{
  "name": "find_orphan_boundaries",
  "arguments": {
    "kinds": ["topic", "http_endpoint"]
  }
}
```

Returns `counts`, `total`, `summary`, and the buckets `unconsumed_producers`, `missing_producers`, `uncalled_endpoints`, `unresolved_clients`, `unused_tables_or_datastores`, `unimplemented_workflow_tasks`, and `unused_schemas`.

Other tools: `list_repos`, `search_symbols`, `get_symbol_context`, `list_boundaries`.

## HTTP routes next to MCP

These are plain HTTP routes on the same Streamable HTTP server, not MCP tools:

| Route | Purpose |
| --- | --- |
| `GET /health` | Liveness: `{"status": "ok"}` |
| `GET /ready` | Readiness: `{"status": "ready", "repos": <n>}` |
| `POST /reindex` | Incremental scan; optional JSON `{"repos": ["order-service"], "full": false}` |
| `POST /import-scip` | Import SCIP indexes |
| `POST /webhooks/git` | GitHub / GitLab push hook |

See [docker-and-kubernetes.md](docker-and-kubernetes.md) for authentication headers.
