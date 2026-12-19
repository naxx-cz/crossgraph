# CrossGraph

CrossGraph is an open-source multi-repo code and system graph engine with an MCP server for AI coding agents and Kubernetes agent harnesses.

It indexes many repositories into one graph: source symbols, HTTP APIs, SQL tables, Kafka topics, and RabbitMQ queues/exchanges. Agents can then search, trace cross-repo calls, and compute blast radius before changing code.

## Architecture

1. **Scan** reads `crossgraph.yaml` (or discovers git repos in a workspace) and walks each repository.
2. **Extract** uses tree-sitter language plugins plus framework, SQL (`sqlglot`), and messaging extractors.
3. **Link** deterministically connects HTTP clients to endpoints, SQL readers/writers to shared tables, and Kafka/RabbitMQ producers to consumers.
4. **Store** persists the graph in SQLite (default, WAL + FTS5) or PostgreSQL.
5. **Serve** exposes CLI commands and MCP tools over stdio or Streamable HTTP.

### Graph model

**Nodes:** `repository`, `file`, `symbol` (`class`, `interface`, `function`, `method`), `http_endpoint`, `http_client_call`, `db_table`, `kafka_topic`, `rabbitmq_queue`, `rabbitmq_exchange`.

**Intra-repo edges:** `CONTAINS`, `DEFINES`, `CALLS`, `IMPORTS`, `INHERITS`.

**Cross-repo edges:** `HTTP_CALLS`, `SQL_READS`, `SQL_WRITES`, `KAFKA_PRODUCES`, `KAFKA_CONSUMES`, `RABBITMQ_PUBLISHES`, `RABBITMQ_CONSUMES`.

Language grammars are loaded optionally. If a grammar package is missing, CrossGraph skips that language and continues.

### Java / Kotlin framework support

| Framework | Languages | HTTP server | HTTP client | Messaging | DB / SQL |
| --- | --- | --- | --- | --- | --- |
| Spring Boot | Java, Kotlin | `@RestController`, `@RequestMapping`, `@GetMapping`… | `@FeignClient`, `RestTemplate` / `WebClient` | `@KafkaListener`, `KafkaTemplate`, `@RabbitListener`, `RabbitTemplate` | JPA `@Entity` / `@Table`, `@Query` |
| Micronaut | Java, Kotlin | `@Controller` + `@Get` / `@Post` / `@Put` / `@Patch` / `@Delete` / `@Head` / `@Options` | `@Client` + method annotations, `HttpClient.exchange/retrieve` | `@KafkaListener` / `@KafkaClient` + `@Topic`, `@RabbitListener` / `@RabbitClient` + `@Queue` / `@Binding` | `@MappedEntity`, `@Query` on JDBC repositories |
| Quarkus / Jakarta REST | Java, Kotlin | `@Path` + `@GET`…`@OPTIONS` | `@RegisterRestClient`, `RestClientBuilder` / `ClientBuilder` | SmallRye `@Incoming` / `@Outgoing` / `@Channel` with `mp.messaging.*` topic/queue resolution | Hibernate / Panache, `@NamedQuery` |
| Helidon MP | Java | Jakarta REST | MicroProfile Rest Client | MicroProfile Reactive Messaging + `microprofile-config.properties` / YAML | JPA |
| Helidon SE | Java | `HttpRouting` / `Routing.builder()` `.get/.post/...` and `.register` | `WebClient` `.get().uri(...)` | — | `DbClient` `query` / `dml` / `createQuery` |
| Ktor | Kotlin | `routing`, nested `route("/base")`, `get/post/...` | `HttpClient.get/post/put/patch/delete/request` | — | — |
| Vert.x Web | Java | `router.get/post/...`, `router.route(HttpMethod, path)` | `WebClient.get/post/requestAbs` | — | — |
| Javalin | Java | `app.get/post/put/patch/delete` | — | — | — |
| Spring JDBC / MyBatis / JPA | Java, Kotlin | — | — | — | `JdbcTemplate` / `JdbcClient`, MyBatis `@Select/@Insert/@Update/@Delete`, `EntityManager.createNativeQuery` |

HTTP paths are normalized with the same helpers across JVM frameworks (`{id}`, `:id`, and template parameters become `{}`) so clients and servers can be linked across repositories. SmallRye channel names are resolved through `application.properties`, `application.yml` / `application.yaml`, or `microprofile-config.properties` when those files define `mp.messaging.incoming|outgoing.<channel>.topic|queue|address|connector`.

## Quickstart

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev
uv run crossgraph init
```

Create `crossgraph.yaml`:

```yaml
name: commerce-demo
repos:
  - name: frontend
    path: ./frontend
  - name: order-service
    path: ./order-service
  - name: inventory-service
    path: ./inventory-service
database:
  url: sqlite:///./.crossgraph/graph.db
```

Scan, search, and inspect impact:

```bash
uv run crossgraph scan
uv run crossgraph search OrderController
uv run crossgraph impact orders
```

A ready-made multi-repo fixture lives in `tests/fixtures/multi-repo`.

```bash
uv run crossgraph scan --config tests/fixtures/multi-repo/crossgraph.yaml --workspace tests/fixtures/multi-repo
```

## MCP server

Local IDE / stdio:

```bash
uv run crossgraph serve --transport stdio
```

Example Cursor / Claude Desktop config:

```json
{
  "mcpServers": {
    "crossgraph": {
      "command": "uv",
      "args": ["run", "crossgraph", "serve", "--transport", "stdio"],
      "cwd": "/path/to/workspace"
    }
  }
}
```

Kubernetes / remote harness (Streamable HTTP):

```bash
uv run crossgraph serve --transport streamable-http --host 0.0.0.0 --port 8000
```

The MCP endpoint is `http://<host>:8000/mcp`. Health checks are available at `/health` and `/ready`.

### MCP tools

| Tool | Purpose |
| --- | --- |
| `list_repos` | Indexed repositories and counts |
| `search_symbols` | Search symbols and related nodes |
| `get_symbol_context` | Node, file, neighbors, and edges |
| `list_boundaries` | HTTP, SQL, Kafka, and RabbitMQ boundaries |
| `trace_cross_repo` | Cross-repo hops from a node |
| `blast_radius` | Downstream/upstream impact across repos |

## Storage

- **SQLite** is the default. CrossGraph enables WAL mode, indexed lookups, and FTS5 search.
- Read-only snapshot mode for distributing a prebuilt graph: `crossgraph serve --readonly` opens SQLite with `immutable=1`.
- **PostgreSQL** is selected with `--db-url` or `CROSSGRAPH_DB_URL`:

```bash
export CROSSGRAPH_DB_URL=postgresql+psycopg://crossgraph:crossgraph@postgres:5432/crossgraph
uv run crossgraph scan --db-url "$CROSSGRAPH_DB_URL"
uv run crossgraph serve --transport streamable-http --host 0.0.0.0 --db-url "$CROSSGRAPH_DB_URL"
```

## Kubernetes

Build and run the sample manifests:

```bash
docker build -t crossgraph:0.1.0 .
kubectl apply -k deploy/k8s
```

The sample Deployment runs the MCP server with Streamable HTTP on port 8000. Mount a workspace or a prebuilt SQLite snapshot, or point `CROSSGRAPH_DB_URL` at PostgreSQL for multi-pod harnesses.

See `deploy/k8s/` for the Deployment, Service, ConfigMap, and PersistentVolumeClaim.

## Development

```bash
uv sync --extra dev
uv run ruff check
uv run pytest
```

## License

MIT
