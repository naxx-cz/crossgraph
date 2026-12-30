# Getting started

This walkthrough takes you from a clean machine to the first cross-repo query.

## Prerequisites

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- Git (required for incremental `git diff` reindexing and for `impact-diff --git-ref`)

CrossGraph does not clone repositories. Check out every service you want to index before scanning.

## Install

After CrossGraph is published to PyPI:

```bash
uvx crossgraph --help
uvx crossgraph --version
uvx crossgraph init
```

`uvx crossgraph==0.2.0` pins a release. `pip install crossgraph` also installs the `crossgraph` console script.

From a git checkout:

```bash
git clone https://github.com/naxx-cz/crossgraph.git
cd crossgraph
uv sync --extra dev
uv run crossgraph --help
```

`uv sync --extra dev` installs the package and the `crossgraph` console script into `.venv`.

## Create a workspace

From the directory that will hold `crossgraph.yaml`:

```bash
uv run crossgraph init
```

`init` writes `crossgraph.yaml` and creates `.crossgraph/`. Pass `--workspace` / `-w` to initialize another directory, and `--force` to overwrite an existing file.

You can also skip `init` and write the file yourself. Paths in `repos[].path` and `repos[].scip_index` are resolved relative to the directory that contains `crossgraph.yaml`.

### Annotated `crossgraph.yaml`

```yaml
# Workspace label stored with the graph metadata.
name: commerce-demo

repos:
  # Short name used by CLI filters, webhooks, and MCP tools.
  - name: frontend
    path: ./frontend

  - name: order-service
    path: ./order-service
    # Optional compiler-grade SCIP index imported automatically after each scan.
    scip_index: ./indexes/order-service.scip

  - name: inventory-service
    path: ./inventory-service

  - name: fulfillment
    path: ./fulfillment

database:
  # SQLite is the default. Use postgresql+psycopg://... for PostgreSQL.
  # CROSSGRAPH_DB_URL or CROSSGRAPH_DATABASE_URL overrides this value.
  url: sqlite:///./.crossgraph/graph.db

# Extra directory names skipped while walking repositories.
# Built-in ignores already include .git, node_modules, .venv, dist, build, target, and similar trees.
ignore: []
```

If `crossgraph.yaml` is missing, CrossGraph discovers repositories:

1. If the workspace itself is a Git checkout, that directory is the only repo.
2. Otherwise every immediate child directory that contains `.git` is a repo.
3. If none of those exist, every immediate child directory that is not a hidden or ignored name is treated as a repo.

A ready-made four-repo fixture ships in this repository:

```bash
uv run crossgraph scan \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

## First scan

```bash
uv run crossgraph scan
```

Useful flags (all verified against `src/crossgraph/cli.py`):

| Flag | Meaning |
| --- | --- |
| `--config` / `-c` | Path to `crossgraph.yaml` |
| `--workspace` / `-w` | Workspace directory (default `.`) |
| `--db-url` | SQLAlchemy URL; overrides env vars and `database.url` |
| `--json` / `--text` | JSON summary (default) or a one-line text summary |
| `--full` | Rebuild the graph from scratch |
| `--repo` | Scan only the named repository; repeat for several names |

The first scan indexes every configured repository and records per-repo `last_commit_sha` plus per-file `content_sha256` / `mtime`. Later scans are incremental:

- Git repositories use `git diff --name-status <last_commit_sha>..HEAD` and `git status --porcelain`, falling back to content hashes after a force-push, shallow clone, or missing commit.
- Non-git folders compare SHA-256 hashes.
- Unchanged files are skipped. Added or modified files are re-extracted. Deleted files drop their symbols, boundaries, and stale cross-repo edges.
- Cross-repo linking is incremental: a change that does not touch boundary nodes skips relink, and a boundary change recomputes only the affected linker families (HTTP, OpenAPI, artifacts, and so on). `--full` still rebuilds every linker edge. Configured `scip_index` files are re-imported after the scan.

Scan JSON includes `repos_scanned`, `files_added`, `files_modified`, `files_deleted`, `files_unchanged`, `duration_ms`, `incremental`, `scanned_repos`, `relink` (`full`, `incremental`, or `skipped`), and `relink_families`.

## Verify the graph

Verify the graph with the query commands below. When you scanned the fixture workspace, keep passing the same `--config` and `--workspace` flags so the CLI opens that graph.

Search for a symbol:

```bash
uv run crossgraph search OrderController \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
uv run crossgraph search listOrders --repo frontend \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

List dangling boundaries:

```bash
uv run crossgraph orphans \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
uv run crossgraph orphans --repo order-service --kind topic --kind http_endpoint \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

`--kind` accepts node kinds such as `http_endpoint`, `kafka_topic`, and `s3_bucket`, plus aliases `topic`, `queue`, `http`, `endpoint`, `db`, `table`, `bpmn`, `dmn`, `soap`, `redis`, `mongo`, `elasticsearch`, `s3`, `schema`, `cache`, `storage`, `artifact`, `grpc`, and `graphql`.

Explain a flow:

```bash
uv run crossgraph explain-flow "POST /api/orders" \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
uv run crossgraph explain-flow listOrders --target orders --direction downstream \
  --config tests/fixtures/multi-repo/crossgraph.yaml \
  --workspace tests/fixtures/multi-repo
```

`--direction` is `downstream` (default), `upstream`, or `both`. `--max-depth` defaults to 5. When `--target` is set, CrossGraph searches for a shortest path instead of a full traversal.

Other query commands:

```bash
uv run crossgraph impact orders
uv run crossgraph impact-diff --repo order-service --git-ref HEAD~1..HEAD
uv run crossgraph impact-diff --repo order-service --changed-file src/main/java/com/example/orders/OrderEvents.java
uv run crossgraph impact-diff --repo order-service --diff ./change.diff
uv run crossgraph impact-diff --repo order-service --diff ./change.diff --format mermaid
uv run crossgraph impact-diff --repo order-service --diff ./change.diff --format html --output impact.html
uv run crossgraph impact orders --format mermaid
```

`impact` defaults to `--depth 5`. `impact-diff` requires `--repo` and one of `--diff`, `--changed-file` (repeatable), or `--git-ref`. `--max-depth` defaults to 3. `--diff` may be a unified diff string or a path to a diff file. `--format mermaid` prints a flowchart of the affected subgraph; `--format html` writes a self-contained report. `--output` saves either format to a file. `--max-items` and `--token-budget` keep diagrams readable and mark truncation.

Query commands also accept `--db-url`, `--config` / `-c`, `--workspace` / `-w`, and `--readonly`.

## Incremental reindexing

```bash
# Re-scan only what changed since the last successful scan.
uv run crossgraph scan

# Rebuild every repository.
uv run crossgraph scan --full

# Reindex selected repositories.
uv run crossgraph scan --repo order-service --repo frontend
```

When the Streamable HTTP server is running, `POST /reindex` performs the same incremental scan. See [docker-and-kubernetes.md](docker-and-kubernetes.md).

## Optional SCIP import

CrossGraph can ingest Sourcegraph SCIP (`.scip` protobuf) indexes. Runtime import does not require the SCIP binaries: CrossGraph decodes the protobuf itself.

Generate indexes in each repository (or in CI), then import them:

```bash
# Java / Kotlin / Scala (Gradle, Maven, or sbt)
scip-java index --output shared-dto.scip

# TypeScript / JavaScript
scip-typescript index --output frontend.scip

# Go
scip-go --output order-service.scip

# Python (writes index.scip; copy it to the path configured in crossgraph.yaml)
scip-python index . --project-name inventory
```

Typical CI install commands:

```bash
# scip-java: follow https://scip-code.github.io/scip-java/
npm install -g @sourcegraph/scip-typescript
go install github.com/sourcegraph/scip-go/cmd/scip-go@latest
npm install -g @sourcegraph/scip-python
```

Import after the files exist:

```bash
uv run crossgraph scan
uv run crossgraph import-scip ./shared-dto.scip --repo shared-dto
uv run crossgraph import-scip ./indexes --repo order-service
uv run crossgraph import-scip ./indexes
```

`import-scip` flags: `--repo`, `--config` / `-c`, `--workspace` / `-w`, `--db-url`. A directory of `<repo>.scip` files imports each stem as the repository name. Re-importing replaces that repo's previous SCIP nodes and edges.

You can also point `repos[].scip_index` at the file so `crossgraph scan` imports it automatically. Missing `scip_index` files are skipped.

Streamable HTTP accepts `POST /import-scip` with `{"path": "./indexes/shared-dto.scip", "repo": "shared-dto"}`, `{"repos": ["order-service"]}`, or an empty body to import every configured `scip_index`.

## Serve MCP

Local IDE / stdio (CLI default transport, host `127.0.0.1`, port `8000`):

```bash
uv run crossgraph serve --transport stdio
```

Streamable HTTP:

```bash
export CROSSGRAPH_API_TOKEN=replace-me
uv run crossgraph serve --transport http --host 0.0.0.0 --port 8080
```

`--transport` accepts `stdio`, `http`, `streamable-http`, `streamable_http`, and `sse`. The MCP endpoint is `/mcp`. Binding a non-loopback host without `CROSSGRAPH_API_TOKEN` fails unless you pass `--allow-unauthenticated`. stdio mode is unchanged. Client configuration lives in [mcp-clients.md](mcp-clients.md).

## Next steps

- [configuration.md](configuration.md) — full `crossgraph.yaml` schema, environment variables, storage, languages
- [mcp-clients.md](mcp-clients.md) — Cursor, Claude, and Kubernetes agent harness setup
- [docker-and-kubernetes.md](docker-and-kubernetes.md) — Docker, Compose, Kubernetes, webhooks
