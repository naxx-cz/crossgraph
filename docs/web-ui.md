# Read-only web UI

`crossgraph serve --transport http` serves a small browser UI at `/ui`. It is read-only: you can inspect repositories, browse the dependency graph, search nodes, and view blast radius. Scanning and reindexing stay on the CLI and HTTP operator routes.

The UI is server-rendered with Jinja templates and a small vanilla JavaScript file. There is no Node or npm build step. The graph is drawn with Cytoscape.js 3.31.2, vendored at `src/crossgraph/ui/static/cytoscape.min.js`.

## Run it locally

```bash
uv run crossgraph scan \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo

uv run crossgraph serve --transport http \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

Open [http://127.0.0.1:8000/ui](http://127.0.0.1:8000/ui).

![CrossGraph UI on the bundled multi-repo fixture](ui-overview.png)

The screenshot above is the fixture workspace `tests/fixtures/multi-repo` after a scan: four repositories, a repo-level dependency graph, and the detail panel.

## What the UI shows

- **Repositories**: configured name and path, last scan SHA and time, file / symbol / node / edge counts, detected languages and frameworks, and boundary kinds.
- **Dependency graph**: a repository-level graph built from boundary edges (HTTP, Kafka, SQL, RabbitMQ, artifacts, Kubernetes, and the other indexed kinds). Pan and zoom with Cytoscape. Click a repository to drill down to its endpoints, topics, tables, and cross-repo links.
- **Search and node detail**: incoming and outgoing edges with confidence, matching rule, and evidence.
- **Blast radius**: for the selected node, the UI lists affected repositories and cross-repo edges, shows the Mermaid source from the existing exporter, and links to the HTML export.

The pages call the read-only JSON API documented in [http-api.md](http-api.md).

## Authentication

The UI reuses the same API token as `/mcp` and `/api`.

Browsers cannot easily attach `Authorization: Bearer` on a first navigation, so `/ui/login` accepts the token in a form and sets an **HttpOnly**, `SameSite=Lax` cookie. Page scripts cannot read that cookie, which keeps the token out of `sessionStorage` if a future XSS bug appears. API clients should keep sending `Authorization: Bearer <token>`. The middleware accepts either the header or the cookie.

`GET /ui/login` and `/ui/static/` stay reachable without a token so the login form can load. Other `/ui` routes redirect to the login page when a token is configured. `/api` still returns `401` JSON.

Loopback binds can omit the token. A non-loopback bind still refuses to start unless `CROSSGRAPH_API_TOKEN` is set or you pass `--allow-unauthenticated`.

## Disable the UI

```bash
uv run crossgraph serve --transport http --no-ui
```

You can also set `ui.enabled: false` in `crossgraph.yaml` or `CROSSGRAPH_UI=0`. `/api` remains available when the UI is off.

```yaml
ui:
  enabled: false
```
