# Configuration reference

Every key, flag, and environment variable below exists in `src/crossgraph/`. Defaults are the CLI / code defaults unless noted.

## `crossgraph.yaml`

CrossGraph loads `crossgraph.yaml` or `crossgraph.yml` from the workspace or any parent directory. `--config` / `-c` selects an explicit file. Relative `path` and `scip_index` values resolve against the directory that contains the config file.

If `--config` points at a missing file, or if the loaded YAML is invalid, the CLI prints a short error and exits with status 1. It does not print a traceback. When no config file is found, CrossGraph discovers repositories as described in [getting-started.md](getting-started.md).

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | string | workspace directory name | Workspace label |
| `repos` | list | discovered repos | Repositories to index |
| `repos[]` | string or mapping | — | A string is treated as a path; the directory name becomes the repo name |
| `repos[].name` | string | directory name of `path` | Stable repository name used by CLI, MCP, and webhooks |
| `repos[].path` | string | repo `name` | Filesystem path to the checkout |
| `repos[].scip_index` | string | unset | Optional `.scip` file imported after scan |
| `database.url` | string | `sqlite:///<workspace>/.crossgraph/graph.db` | SQLAlchemy URL |
| `db_url` | string | unset | Top-level alias for `database.url` |
| `ignore` | list of strings | `[]` | Extra directory names skipped while walking files |
| `auth.api_token` | string | unset | Optional HTTP API token. Prefer `CROSSGRAPH_API_TOKEN` in production. |
| `auth.api_tokens` | list of strings or comma-separated string | unset | Additional HTTP API tokens for rotation. Merged with env tokens. |
| `ui.enabled` | boolean | `true` | Serve the read-only web UI at `/ui`. `--no-ui` or `CROSSGRAPH_UI=0` also disables it. |

Example:

```yaml
name: commerce-demo
repos:
  - name: frontend
    path: ./frontend
  - name: order-service
    path: ./order-service
    scip_index: ./indexes/order-service.scip
  - ./inventory-service
database:
  url: sqlite:///./.crossgraph/graph.db
ignore:
  - generated
# Prefer CROSSGRAPH_API_TOKEN over committing secrets here.
# auth:
#   api_tokens:
#     - current-token
#     - previous-token
```

If `repos` is empty or omitted, CrossGraph discovers repositories as described in [getting-started.md](getting-started.md).

Built-in ignored directory names: `.git`, `.hg`, `.svn`, `.idea`, `.vscode`, `.venv`, `venv`, `node_modules`, `dist`, `build`, `target`, `out`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, `vendor`, `.gradle`, `.mvn`, `coverage`.

## Environment variables

| Variable | Used by | Meaning |
| --- | --- | --- |
| `CROSSGRAPH_DB_URL` | CLI config resolution and MCP fallback | Canonical database URL. Overrides `database.url` / `db_url`. |
| `CROSSGRAPH_DATABASE_URL` | same | Alias for `CROSSGRAPH_DB_URL`. Used when `CROSSGRAPH_DB_URL` is unset. |
| `CROSSGRAPH_API_TOKEN` | Streamable HTTP | Bearer token for `/mcp`, `/api`, and `/ui` routes. Comma-separated values are accepted for rotation. |
| `CROSSGRAPH_UI` | Streamable HTTP | Set to `0`, `false`, `no`, or `off` to disable the web UI. |
| `CROSSGRAPH_API_TOKENS` | Streamable HTTP | Extra comma-separated API tokens, merged with `CROSSGRAPH_API_TOKEN`. |
| `CROSSGRAPH_WEBHOOK_SECRET` | Streamable HTTP | When set, protects `/webhooks/git` with GitHub HMAC or a GitLab token. Also accepted on `/reindex` and `/import-scip`. Missing values log a loud warning. |
| `CROSSGRAPH_READONLY` | MCP fallback `get_queries()` only | `1` / `true` / `yes` opens the fallback store read-only. `crossgraph serve --readonly` is the supported way to start a read-only server. |
| `CROSSGRAPH_MCP_TOKEN_BUDGET` | MCP tools | Default estimated token budget for compact MCP responses. Default `4000`. Each tool also accepts `token_budget`. |
| `CROSSGRAPH_TEST_DATABASE_URL` | pytest only | Enables PostgreSQL tests in `tests/test_incremental_postgres.py` and `tests/test_postgres_backend.py`. CI runs those tests against a Postgres service container. |

Resolution order for the database URL:

1. CLI `--db-url`
2. `CROSSGRAPH_DB_URL`
3. `CROSSGRAPH_DATABASE_URL`
4. `db_url` or `database.url` in `crossgraph.yaml`
5. `sqlite:///<workspace>/.crossgraph/graph.db`

`--readonly` rewrites SQLite URLs to `immutable=1` read-only mode. It does not change PostgreSQL URLs; the store still refuses writes when the server is started with `--readonly`.

## CLI

```text
crossgraph --version
crossgraph init [--workspace DIR] [--force]
crossgraph scan [--config FILE] [--workspace DIR] [--db-url URL] [--json/--text] [--full] [--repo NAME]
crossgraph import-scip PATH [--repo NAME] [--config FILE] [--workspace DIR] [--db-url URL]
crossgraph search QUERY [--kind KIND] [--repo NAME] [--limit N] [--db-url URL] [--config FILE] [--workspace DIR] [--readonly]
crossgraph impact TARGET [--depth N] [--format json|mermaid|html] [--output FILE] [--max-items N] [--token-budget N] [--db-url URL] [--config FILE] [--workspace DIR] [--readonly]
crossgraph impact-diff --repo NAME [--diff TEXT_OR_FILE] [--changed-file PATH] [--git-ref RANGE] [--max-depth N] [--format json|mermaid|html] [--output FILE] [--max-items N] [--token-budget N] ...
crossgraph orphans [--repo NAME] [--kind KIND] [--db-url URL] [--config FILE] [--workspace DIR] [--readonly]
crossgraph explain-flow START [--target NAME] [--direction downstream|upstream|both] [--max-depth N] ...
crossgraph serve [--db-url URL] [--config FILE] [--workspace DIR] [--transport stdio|http|streamable-http|sse] [--host HOST] [--port PORT] [--readonly] [--allow-unauthenticated] [--no-ui]
```

Defaults: `scan --json`, `search --limit 25`, `impact --depth 5 --format json --max-items 25`, `impact-diff --max-depth 3 --format json --max-items 25`, `explain-flow --direction downstream --max-depth 5`, `serve --transport stdio --host 127.0.0.1 --port 8000`. Mermaid and HTML exports also default `--token-budget` to 4000.

## SQLite vs PostgreSQL

**SQLite** is the default. CrossGraph enables WAL, `foreign_keys=ON`, `synchronous=NORMAL`, indexed lookups, and FTS5 search. Incremental scans persist `scan_repos` (`last_commit_sha`, `last_scanned_at`) and `file_hashes` (`content_sha256`, `mtime`).

Use SQLite for a single writer: a laptop, one Docker container, or one Kubernetes pod with a ReadWriteOnce volume.

**PostgreSQL** is selected with a SQLAlchemy URL:

```bash
export CROSSGRAPH_DB_URL=postgresql+psycopg://crossgraph:crossgraph@postgres:5432/crossgraph
uv run crossgraph scan --db-url "$CROSSGRAPH_DB_URL"
uv run crossgraph serve --transport http --host 0.0.0.0 --port 8080 --db-url "$CROSSGRAPH_DB_URL"
```

The runtime depends on `psycopg` (`psycopg[binary]`). Prefer PostgreSQL when several processes share one graph, for example a Compose stack or a multi-pod harness. CrossGraph creates tables on startup and upgrades older graphs in place: schema version 2 adds `confidence`, `rule`, and `evidence` on `edges`. It does not run a separate migration tool. Search on PostgreSQL uses SQL `ILIKE` rather than SQLite FTS5. GitHub Actions runs the storage and graph tests against Postgres 16 in addition to the default SQLite suite.

Read-only snapshot mode: `crossgraph serve --readonly` opens SQLite with `immutable=1`. `/reindex`, `/import-scip`, and `/webhooks/git` return 403.

## HTTP routes

Available when `serve` uses `http`, `streamable-http`, `streamable_http`, or `sse`:

HTTP authentication is opt-in and shared by `/mcp`, the read-only JSON API under `/api`, and the web UI at `/ui`. Set `CROSSGRAPH_API_TOKEN` (or `auth.api_tokens` in `crossgraph.yaml`) to require `Authorization: Bearer <token>`. Multiple comma-separated tokens are accepted so a replacement token can overlap with the previous one. Browser users can sign in at `/ui/login`; the UI stores the token in an HttpOnly cookie. API clients should keep sending the Bearer header.

`GET /health` and `GET /ready` stay unauthenticated for probes. `POST /webhooks/git` keeps GitHub HMAC / GitLab token checks and does not require the MCP API token.

stdio MCP (`crossgraph serve --transport stdio`) and the GitHub Action do not use this HTTP auth.

If the HTTP server binds a non-loopback host with no API token, CrossGraph refuses to start unless `--allow-unauthenticated` is passed. Loopback binds (`127.0.0.1`, `localhost`, `::1`) still start without a token and log a warning.

| Route | Auth |
| --- | --- |
| `GET /health` | none; JSON `{"status": "ok"}` |
| `GET /ready` | none; JSON `{"status": "ready", "repos": <n>}` |
| MCP `/mcp` | `Authorization: Bearer <api token>` when an API token is configured |
| `GET /api`, `/api/repos`, `/api/graph`, `/api/search`, `/api/nodes/{id}`, `/api/blast-radius` | same as `/mcp`; read-only JSON API documented in [http-api.md](http-api.md) |
| `GET /ui` | same as `/mcp`; unauthenticated browsers are redirected to `/ui/login`. Documented in [web-ui.md](web-ui.md) |
| `GET`/`POST /ui/login` | none for the form; a valid token sets an HttpOnly cookie |
| `GET /ui/static/*` | none; CSS, JavaScript, and vendored Cytoscape.js |
| `POST /reindex` | API token, or `CROSSGRAPH_WEBHOOK_SECRET` via Bearer / `X-Crossgraph-Token` / `X-Webhook-Secret` |
| `POST /import-scip` | same as `/reindex` |
| `POST /webhooks/git` | GitHub `X-Hub-Signature-256`; GitLab `X-Gitlab-Token`; otherwise the `/reindex` token headers |

## Supported languages, frameworks, and boundaries

Language grammars load optionally. If a grammar package is missing, CrossGraph skips that language and continues. `.cs` files fall back to regex symbol extraction when `tree-sitter-c-sharp` is missing.

Indexed languages / file types: Python, JavaScript, TypeScript / TSX, Java, Kotlin, Go, C#, Protocol Buffers, GraphQL SDL, BPMN, DMN, plus YAML / JSON / SQL / XML contracts listed below.

### Graph nodes

`repository`, `file`, `symbol` (`class`, `interface`, `function`, `method`), `http_endpoint`, `http_client_call`, `db_table`, `scheduled_job`, `kafka_topic`, `jms_destination`, `rabbitmq_queue`, `rabbitmq_exchange`, `nats_subject`, `sqs_queue`, `sns_topic`, `grpc_service`, `grpc_method`, `graphql_operation`, `k8s_service`, `infra_service`, `bpmn_process`, `bpmn_task_topic`, `bpmn_message`, `dmn_decision`, `artifact`, `soap_operation`, `schema_type`, `redis_key`, `mongo_collection`, `elasticsearch_index`, `s3_bucket`, `scip_symbol`.

### Java / Kotlin frameworks

| Framework | HTTP server | HTTP client | Messaging | DB / SQL / scheduling |
| --- | --- | --- | --- | --- |
| Spring Boot | `@RestController` / `@Controller`, class- and method-level `@RequestMapping` (path arrays, `method`), `@GetMapping` / `@PostMapping` / `@PutMapping` / `@PatchMapping` / `@DeleteMapping`, `${property}` placeholders from `application.yml` / `application.properties`, `server.servlet.context-path`, WebFlux `RouterFunctions` | `@FeignClient` (`name` / `value` / `url` / `path`), `@HttpExchange` / `@GetExchange`…, `RestTemplate`, `WebClient`, Spring 6 `RestClient` | `@KafkaListener` (`topics`, `topicPattern`, `topicPartitions`, class-level + `@KafkaHandler`), `KafkaTemplate.send` / `sendDefault`, Spring Cloud Stream bindings and `@StreamListener`, `@JmsListener`, `JmsTemplate`, `@RabbitListener` (`queues` and `@QueueBinding`), `RabbitTemplate`, `Queue` / `Exchange` / `Binding` `@Bean` declarations | JPA `@Entity` / `@Table(name, schema)` with snake_case defaults, `@SecondaryTable`, `@JoinTable`, Spring Data repositories, Spring Data JDBC `@Table`, `JdbcTemplate` / `NamedParameterJdbcTemplate`, `@Query`; `@Scheduled`, ShedLock `@SchedulerLock`, Quartz jobs |
| Micronaut | `@Controller(path)` + `@Get` / `@Post` / `@Put` / `@Patch` / `@Delete` / `@Head` / `@Options` (`value` / `uri` / `uris`), `${...}` placeholders, `micronaut.server.context-path` | declarative `@Client(id/value/path)` with `micronaut.http.services.<id>.url`, `HttpClient` literal calls | `@KafkaListener` / `@KafkaClient` + `@Topic`, `@RabbitListener` / `@Queue`, `@RabbitClient` / `@Binding` | `@MappedEntity`, JPA `@Entity`, Micronaut Data repositories, `@Scheduled` |
| Quarkus | JAX-RS `@Path` + `@GET`…`@OPTIONS`, `@ApplicationPath`, `quarkus.http.root-path` / `quarkus.rest.path`, Reactive Routes `@Route` / `@RouteBase` | `@RegisterRestClient(configKey/baseUri)` with `quarkus.rest-client.<configKey>.url`, `RestClientBuilder` / `ClientBuilder` | SmallRye `@Incoming` / `@Outgoing` / `@Channel` + `Emitter`, resolved via `mp.messaging.*` | Panache `PanacheEntity` / `PanacheRepository`, `@Table`, `@NamedQuery`, `@Scheduled(every/cron)` |
| Jakarta EE / Java EE | JAX-RS `@Path` + `@GET`…`@OPTIONS` (`jakarta.ws.rs` and `javax.ws.rs`), `@ApplicationPath`, `web.xml` Jersey / RESTEasy servlet mapping, sub-resource locators, `@WebServlet(urlPatterns)` and `web.xml` servlet mappings | MicroProfile REST Client (`configKey`, FQCN or simple name `/mp-rest/url` from `microprofile-config.properties`), JAX-RS Client API `target` / `path` / verb chains when URLs are static | `@MessageDriven` `destination` / `destinationLookup`, `@Resource` `Queue` / `Topic` + `JMSContext.createProducer().send`, MicroProfile Reactive Messaging via `microprofile-config.properties` | JPA `@Entity` / `@Table` and `persistence.xml` `<class>` listings, EJB `@Schedule` timers |
| Helidon MP | Jakarta REST | MicroProfile Rest Client | MicroProfile Reactive Messaging | JPA |
| Helidon SE | `HttpRouting` / `Routing.builder()` | `WebClient` | — | `DbClient` |
| Ktor | `routing`, nested `route` | `HttpClient.get/post/...` | — | — |
| Vert.x Web | `router.get/post/...` | `WebClient` | — | — |
| Javalin | `app.get/post/...` | — | — | — |
| Spring JDBC / MyBatis / JPA | — | — | — | `JdbcTemplate` / `NamedParameterJdbcTemplate` / `JdbcClient`, MyBatis annotations, `createNativeQuery` |

Known limitations: runtime-built URLs and non-literal `Client.path` arguments stay unmatched except for a `{}` segment; programmatic JAX-RS registration, servlet filters, JMS selectors, temporary destinations, EJB remote interfaces, CDI events, and `orm.xml` overrides are not extracted. Sub-resource locators resolve when the return type is a class in the same repository. `%profile.` Quarkus keys are ignored.

### Messaging

Spring / Micronaut / SmallRye Kafka and RabbitMQ; Spring JMS destinations; Kafka Streams; Spring Cloud Stream functional bindings; native Java, Python, Go, and Node Kafka clients; polyglot RabbitMQ (pika, aio-pika, amqplib, amqp); NATS / JetStream; AWS SQS / SNS; AsyncAPI 2.x / 3.x; Celery task names and MassTransit message types as RabbitMQ queue boundaries.

### RPC, GraphQL, OpenAPI, and web

gRPC for `.proto` plus Java, Kotlin, Go, Python, and JS / TS clients and servers. GraphQL SDL, Spring GraphQL, SmallRye GraphQL, Netflix DGS, NestJS GraphQL, Apollo / Yoga, Strawberry / Ariadne / Graphene. OpenAPI 3.x and Swagger 2.0. NestJS, Express, Fastify, Hono, Next.js App and Pages routers, Angular `HttpClient`, Axios, `fetch` / `ky` / `ofetch` / `$fetch`, TanStack Query, SWR.

### Python, Go, and .NET backends

FastAPI / Starlette, Flask, Django / DRF, `requests` / `httpx` / `aiohttp`, SQLAlchemy, Celery. Gin, Echo, Fiber, Chi / `net/http`, Go HTTP clients, `database/sql` / `sqlx` / GORM. ASP.NET Core controllers and Minimal APIs, `HttpClient`, Refit, EF Core, MassTransit, Confluent.Kafka.

### Migrations, infrastructure, workflows, artifacts, contracts, datastores

Flyway, Liquibase XML / YAML / SQL, Prisma, TypeORM, Drizzle. Kubernetes, Helm, Docker Compose, and properties wiring. Flowable, Camunda 7, Activiti, Camunda 8 / Zeebe, DMN 1.1+. Maven, Gradle, npm, Go modules, `pyproject.toml`, NuGet. WSDL / XSD, JAX-WS, Spring-WS, Apache CXF, WCF, Avro, JSON Schema. Redis, MongoDB, Elasticsearch, S3 across the languages above.

HTTP paths normalize `{id}`, `:id`, `[id]`, and `${id}` to `{}` so clients and servers can link across repositories. Unresolved Spring property placeholders such as `${api.prefix}` stay intact. A concrete segment such as `sku-1` also matches a `{}` route parameter. Cross-repo links record the matching rule, a confidence score, and source evidence.
