# CrossGraph on Kubernetes

These manifests run the CrossGraph Streamable HTTP MCP server next to AI coding agents.

Agents in the cluster should call:

```text
http://crossgraph.crossgraph.svc.cluster.local:8080/mcp
```

Health checks:

- Liveness: `GET /health` → `{"status": "ok"}`
- Readiness: `GET /ready` → `{"status": "ready", "repos": <n>}`

## What gets created

| File | Purpose |
| --- | --- |
| `namespace.yaml` | Optional `crossgraph` namespace |
| `configmap.yaml` | Runtime env plus a multi-repo `crossgraph.yaml` |
| `secret.example.yaml` | Placeholders for PostgreSQL, API token, webhook secret, and Git clone credentials |
| `pvc.yaml` | SQLite/data volume and cloned-repository volume |
| `deployment.yaml` | Non-root MCP server on port 8080 with `/health` and `/ready` probes |
| `service.yaml` | ClusterIP Service on port 8080 |
| `cronjob-reindex.yaml` | Incremental `POST /reindex` every 15 minutes |
| `kustomization.yaml` | `kubectl apply -k deploy/kubernetes` |

`secret.example.yaml` is **not** applied by Kustomize. Copy it, fill in real values, and apply it separately.

## Apply

1. Build or pull the image:

```bash
docker build -t crossgraph:0.2.0 .
# or
docker pull ghcr.io/naxx-cz/crossgraph:latest
```

2. Edit `configmap.yaml` so `repos[].path` matches directories on the repos PVC (`/repos/<name>`).

3. Create the webhook / database Secret:

```bash
cp deploy/kubernetes/secret.example.yaml deploy/kubernetes/secret.yaml
# edit CHANGE_ME values
kubectl apply -f deploy/kubernetes/secret.yaml
```

If you stay on SQLite, you can omit the PostgreSQL keys. The Deployment treats the Secret as optional.

4. Apply the rest:

```bash
kubectl apply -k deploy/kubernetes
# equivalent:
kubectl apply -f deploy/kubernetes/namespace.yaml
kubectl apply -f deploy/kubernetes/configmap.yaml
kubectl apply -f deploy/kubernetes/pvc.yaml
kubectl apply -f deploy/kubernetes/deployment.yaml
kubectl apply -f deploy/kubernetes/service.yaml
kubectl apply -f deploy/kubernetes/cronjob-reindex.yaml
```

5. Populate `/repos` (and optional `/scip` files) on the `crossgraph-repos` volume, then trigger the first scan:

```bash
kubectl -n crossgraph exec deploy/crossgraph -- \
  crossgraph scan --workspace /workspace --config /workspace/crossgraph.yaml
```

CrossGraph does not clone repositories. Use an init container, Job, or GitOps sync to check out each repo onto the PVC before scanning.

## Customize

- **Image**: change `spec.template.spec.containers[0].image` in `deployment.yaml`.
- **PostgreSQL**: put a SQLAlchemy URL in the Secret as `CROSSGRAPH_DB_URL` (canonical) or `CROSSGRAPH_DATABASE_URL` (alias) and point it at your database Service. The image defaults to SQLite at `/data/graph.db`. `CROSSGRAPH_DB_URL` wins when both variables are set. An environment URL overrides `database.url` in `crossgraph.yaml`.
- **API auth**: set `CROSSGRAPH_API_TOKEN` in `crossgraph-secret`. The Deployment binds `0.0.0.0`, so the process refuses to start without a token unless you add `--allow-unauthenticated`. Agents must send `Authorization: Bearer <token>` to `/mcp`. Comma-separated tokens are accepted during rotation.
- **Webhook auth**: set `CROSSGRAPH_WEBHOOK_SECRET`. `/reindex` then accepts that secret or the API token. GitHub push webhooks must send `X-Hub-Signature-256`. GitLab must send `X-Gitlab-Token`. Missing webhook secrets log a loud warning.
- **Reindex schedule**: edit `spec.schedule` in `cronjob-reindex.yaml`. The CronJob calls `POST /reindex`. You can instead run `crossgraph scan` in a CronJob that mounts the same volumes.
- **Read-only snapshot**: add `--readonly` to the Deployment args. `/reindex`, `/import-scip`, and `/webhooks/git` then return 403.

## Verify

```bash
kubectl -n crossgraph get pods,svc,cronjob
kubectl -n crossgraph port-forward svc/crossgraph 8080:8080
curl -sS http://127.0.0.1:8080/health
curl -sS http://127.0.0.1:8080/ready
```

See `docs/docker-and-kubernetes.md` for webhook setup, environment variables, and troubleshooting.
