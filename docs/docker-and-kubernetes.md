# Docker, Compose, and Kubernetes

This guide runs CrossGraph as a containerized Streamable HTTP MCP server. CLI defaults stay `--port 8000`; the image, Compose file, and Kubernetes manifests listen on **8080**.

CrossGraph does not clone or pull repositories. Mount or populate checkouts yourself. The image includes `git` so incremental scans can run `git diff` and `git status` inside those checkouts.

## Build the image

```bash
docker build -t crossgraph:0.1.0 .
```

The multi-stage `Dockerfile` uses `python:3.12-slim` and `uv sync --frozen --no-dev`, runs as user `crossgraph` (UID 10001), sets `PYTHONUNBUFFERED=1`, exposes 8080, and health-checks `GET /health`.

Published images (from `main` and `v*` tags):

```bash
docker pull ghcr.io/palaondra/crossgraph:latest
```

## Run the HTTP server

SQLite on a named volume:

```bash
docker run --rm -p 8080:8080 \
  -v "$PWD/crossgraph.yaml:/workspace/crossgraph.yaml:ro" \
  -v "$PWD/repos:/workspace/repos" \
  -v "$PWD/scip:/workspace/scip:ro" \
  -v crossgraph-data:/data \
  crossgraph:0.1.0
```

The default command is:

```text
crossgraph serve --transport http --host 0.0.0.0 --port 8080 --workspace /workspace
```

MCP: `http://localhost:8080/mcp`  
Health: `http://localhost:8080/health` → `{"status": "ok"}`

Point `crossgraph.yaml` repo paths at the mounted directories, for example `./repos/order-service`.

## One-off CLI commands

The entrypoint accepts either a bare subcommand or a leading `crossgraph`:

```bash
docker run --rm \
  -v "$PWD/crossgraph.yaml:/workspace/crossgraph.yaml:ro" \
  -v "$PWD/repos:/workspace/repos" \
  -v crossgraph-data:/data \
  crossgraph:0.1.0 scan --workspace /workspace --config /workspace/crossgraph.yaml

docker run --rm \
  -v "$PWD:/workspace" \
  -v crossgraph-data:/data \
  crossgraph:0.1.0 crossgraph import-scip /workspace/scip --workspace /workspace

docker run --rm \
  -v "$PWD:/workspace" \
  -v crossgraph-data:/data \
  crossgraph:0.1.0 orphans --workspace /workspace --config /workspace/crossgraph.yaml
```

The image default `CROSSGRAPH_DB_URL` is `sqlite:////data/graph.db`.

## Docker Compose with PostgreSQL

```bash
cp .env.example .env
mkdir -p repos scip
# clone each service into ./repos/<name>
# edit crossgraph.yaml so repos[].path is ./repos/<name>
docker compose up --build
```

Compose starts:

- `postgres` (`postgres:16-alpine`) with a persistent volume and `pg_isready` health check
- `crossgraph`, built from `.` (or `CROSSGRAPH_IMAGE`), waiting until Postgres is healthy

Compose sets both `CROSSGRAPH_DB_URL` and `CROSSGRAPH_DATABASE_URL` to the Postgres SQLAlchemy URL, overriding the image SQLite default. After both services are healthy:

```bash
docker compose exec crossgraph crossgraph scan --workspace /workspace --config /workspace/crossgraph.yaml
curl -sS http://127.0.0.1:8080/health
curl -sS http://127.0.0.1:8080/ready
```

Then connect an MCP client to `http://localhost:8080/mcp`.

Stop the stack with `docker compose down`. Add `-v` only when you intend to delete the Postgres volume.

## Environment variables

| Variable | Default in image / Compose | Meaning |
| --- | --- | --- |
| `CROSSGRAPH_DB_URL` | `sqlite:////data/graph.db` in the image | Canonical SQLAlchemy URL |
| `CROSSGRAPH_DATABASE_URL` | Compose Postgres URL | Alias used when `CROSSGRAPH_DB_URL` is unset |
| `CROSSGRAPH_WEBHOOK_SECRET` | empty | Enables auth on `/reindex`, `/import-scip`, `/webhooks/git` |
| `PYTHONUNBUFFERED` | `1` | Unbuffered logs |
| `CROSSGRAPH_IMAGE` | `crossgraph:local` | Compose image name |
| `CROSSGRAPH_PORT` | `8080` | Host port published by Compose |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `crossgraph` | Postgres bootstrap |

`--db-url` still overrides every environment variable.

## Kubernetes architecture for an AI-agent harness

```text
  agent pods  --->  Service crossgraph:8080  --->  Deployment (MCP /mcp)
                                                      |
                                                      +--> PVC crossgraph-data   (SQLite, optional)
                                                      +--> PVC crossgraph-repos  (/repos, optional SCIP files)
                                                      +--> optional external Postgres
  GitHub/GitLab --> POST /webhooks/git
  CronJob       --> POST /reindex
```

Apply:

```bash
docker build -t crossgraph:0.1.0 .
# load or push the image the cluster can pull, then:
cp deploy/kubernetes/secret.example.yaml deploy/kubernetes/secret.yaml
# edit placeholders
kubectl apply -f deploy/kubernetes/secret.yaml
kubectl apply -k deploy/kubernetes
```

`kubectl apply -f deploy/kubernetes/` also works if you apply `secret.yaml` yourself; Kustomize does not include the example Secret.

Agents should use:

```text
http://crossgraph.crossgraph.svc.cluster.local:8080/mcp
```

Populate `/repos/<name>` on `crossgraph-repos` before the first scan. The sample ConfigMap expects `frontend`, `order-service`, and `inventory-service`, plus an optional `/repos/scip/order-service.scip`.

First scan:

```bash
kubectl -n crossgraph exec deploy/crossgraph -- \
  crossgraph scan --workspace /workspace --config /workspace/crossgraph.yaml
```

Details and customization live in `deploy/kubernetes/README.md`. Older sample manifests remain in `deploy/k8s/` and still listen on port 8000.

The Deployment runs as UID 10001, drops capabilities, and probes `/ready` and `/health`. Use one replica with SQLite. Switch to PostgreSQL before scaling writers.

## GitHub and GitLab webhooks

`POST /webhooks/git` accepts:

- GitHub `X-GitHub-Event: push` (and `ping`, which returns `{"status": "ok", "detail": "pong"}`)
- GitLab `X-Gitlab-Event: Push Hook`

The handler matches `repository.name`, `repository.full_name`, `project.name`, `project.path_with_namespace`, and similar URL fields against `repos[].name` and the repo directory name, then incrementally reindexes that repository.

Set `CROSSGRAPH_WEBHOOK_SECRET` in production.

GitHub:

1. Payload URL: `https://<host>/webhooks/git`
2. Content type: `application/json`
3. Secret: the same value as `CROSSGRAPH_WEBHOOK_SECRET`
4. Events: Just the push event
5. GitHub sends `X-Hub-Signature-256: sha256=<hmac>` over the raw body

GitLab:

1. URL: `https://<host>/webhooks/git`
2. Secret token: the same value as `CROSSGRAPH_WEBHOOK_SECRET`
3. Trigger: Push events
4. GitLab sends `X-Gitlab-Token`

Manual reindex:

```bash
curl -X POST http://127.0.0.1:8080/reindex \
  -H "Authorization: Bearer $CROSSGRAPH_WEBHOOK_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"full": false}'
```

Optional body: `{"repos": ["order-service"], "full": false}`. Concurrent reindex requests are serialized.

`--readonly` makes `/reindex`, `/import-scip`, and `/webhooks/git` return 403.

The webhook updates the graph from files already on disk. Pair it with a sidecar, Job, or GitOps sync that pulls the new commit into the mounted checkout; otherwise the scan still sees the previous working tree.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `/health` fails | Container listens on 8080 inside Docker/K8s. CLI default is 8000 unless you pass `--port`. |
| `/ready` returns 503 | Database URL is wrong, Postgres is not reachable, or the SQLite volume is not writable by UID 10001. |
| Scan finds zero repos | `crossgraph.yaml` paths must exist inside the container (`/workspace/repos/...` or `/repos/...`). |
| Incremental scan re-reads every file | The checkout is not a Git repo at `repos[].path` (no `.git`), or `git` cannot read it. The image marks all directories as `safe.directory`. |
| `POST /reindex` returns 401 | `CROSSGRAPH_WEBHOOK_SECRET` is set and the request lacks a matching Bearer / `X-Crossgraph-Token` header. |
| GitHub webhook returns 401 | Secret mismatch or missing `X-Hub-Signature-256`. |
| Webhook returns `ignored` | Payload repository name does not match `crossgraph.yaml`. |
| Compose app exits immediately | `./crossgraph.yaml` is missing; Compose bind-mounts that file. |
| Permission errors on `/data` or `/repos` | Volumes must be writable by UID 10001 (`fsGroup: 10001` in the sample Deployment). |
| MCP client cannot connect | Use Streamable HTTP at `/mcp`, not `/`. Confirm the Service port (8080 in `deploy/kubernetes`, 8000 in `deploy/k8s`). |

Logs: `docker compose logs -f crossgraph` or `kubectl -n crossgraph logs deploy/crossgraph`.
