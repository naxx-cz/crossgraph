# CrossGraph

CrossGraph is an open-source multi-repo code and system graph engine with an MCP server for AI coding agents and Kubernetes agent harnesses.

It indexes many repositories into one graph: source symbols, HTTP APIs, OpenAPI / Swagger contracts, SQL tables, schema migrations, Kafka topics, RabbitMQ queues/exchanges, NATS subjects, AWS SQS/SNS destinations, gRPC methods, GraphQL operations, Kubernetes / Helm / Compose service wiring, BPMN / DMN workflows, published library artifacts, SOAP / WSDL / XSD operations, Avro / JSON Schema contracts, Redis keys, MongoDB collections, Elasticsearch indices, S3 buckets, and optional compiler-grade SCIP symbols. Agents can then search, trace cross-repo calls, and compute blast radius before changing code.

## Architecture

1. **Scan** reads `crossgraph.yaml` (or discovers git repos in a workspace) and walks each repository. The default scan is incremental: Git diffs and SHA-256 file hashes skip unchanged files, re-extract added or modified files, prune deleted files, and refresh cross-repo linker edges.
2. **Extract** uses tree-sitter language plugins plus framework, SQL (`sqlglot`), messaging, gRPC / Protobuf, GraphQL, OpenAPI / Swagger, Node.js / frontend HTTP, Python / Go / .NET backend, schema-migration, infrastructure, BPMN / DMN, build-manifest artifact, SOAP / WSDL / XSD, Avro / JSON Schema, and Redis / MongoDB / Elasticsearch / S3 extractors.
3. **Link** deterministically connects HTTP clients to endpoints, OpenAPI contracts to matching servers, SQL readers/writers to shared tables, Kafka/RabbitMQ/NATS/SQS/SNS producers to consumers, gRPC / GraphQL callers to shared methods and operations, env-var HTTP clients to the service named by Kubernetes, Helm, Compose, or properties, BPMN processes to delegates, task workers, messages, called processes, and DMN decisions, consumed Maven / npm / Go / PyPI / NuGet coordinates to artifacts published by repositories in the workspace, SOAP servers and clients to shared WSDL operations, Avro / JSON Schema / XSD types to the code and Kafka producers or consumers that use them, Redis / MongoDB / Elasticsearch / S3 readers and writers that share the same normalized key, collection, index, or bucket, and SCIP definitions / references / implementations that share a canonical symbol across repositories.
4. **Store** persists the graph in SQLite (default, WAL + FTS5) or PostgreSQL.
5. **Serve** exposes CLI commands and MCP tools over stdio or Streamable HTTP.

### Graph model

**Nodes:** `repository`, `file`, `symbol` (`class`, `interface`, `function`, `method`), `http_endpoint`, `http_client_call`, `db_table`, `kafka_topic`, `rabbitmq_queue`, `rabbitmq_exchange`, `nats_subject`, `sqs_queue`, `sns_topic`, `grpc_service`, `grpc_method`, `graphql_operation`, `k8s_service`, `infra_service`, `bpmn_process`, `bpmn_task_topic`, `bpmn_message`, `dmn_decision`, `artifact`, `soap_operation`, `schema_type`, `redis_key`, `mongo_collection`, `elasticsearch_index`, `s3_bucket`, `scip_symbol`.

**Intra-repo edges:** `CONTAINS`, `DEFINES`, `CALLS`, `IMPORTS`, `INHERITS`.

**Cross-repo edges:** `HTTP_CALLS`, `SQL_READS`, `SQL_WRITES`, `SQL_DEFINES`, `SQL_REFERENCES`, `KAFKA_PRODUCES`, `KAFKA_CONSUMES`, `RABBITMQ_PUBLISHES`, `RABBITMQ_CONSUMES`, `NATS_PUBLISHES`, `NATS_CONSUMES`, `SQS_SENDS`, `SQS_CONSUMES`, `SNS_PUBLISHES`, `GRPC_DEFINES`, `GRPC_IMPLEMENTS`, `GRPC_CALLS`, `GRAPHQL_DEFINES`, `GRAPHQL_RESOLVES`, `GRAPHQL_CALLS`, `OPENAPI_DEFINES`, `DEPENDS_ON`, `BPMN_DEFINES`, `BPMN_CALLS_PROCESS`, `BPMN_DELEGATES_TO`, `BPMN_PUBLISHES_TASK`, `BPMN_HANDLES_TASK`, `BPMN_STARTS_PROCESS`, `BPMN_SENDS_MESSAGE`, `BPMN_RECEIVES_MESSAGE`, `DMN_DEFINES`, `DMN_EVALUATES`, `PROVIDES_ARTIFACT`, `DEPENDS_ON_ARTIFACT`, `IMPORTS_BOM`, `SOAP_DEFINES`, `SOAP_IMPLEMENTS`, `SOAP_CALLS`, `SCHEMA_DEFINES`, `SCHEMA_USES`, `REDIS_READS`, `REDIS_WRITES`, `REDIS_PUBLISHES`, `REDIS_SUBSCRIBES`, `MONGO_READS`, `MONGO_WRITES`, `ELASTICSEARCH_READS`, `ELASTICSEARCH_WRITES`, `S3_READS`, `S3_WRITES`, `SCIP_DEFINES`, `SCIP_REFERENCES`, `SCIP_IMPLEMENTS`.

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

### Messaging & Event Streaming support

| Stack | Languages | Produce / send | Consume / subscribe | Graph nodes |
| --- | --- | --- | --- | --- |
| Spring Kafka / Rabbit | Java, Kotlin | `KafkaTemplate.send`, `RabbitTemplate.convertAndSend` | `@KafkaListener`, `@RabbitListener` | `kafka_topic`, `rabbitmq_queue`, `rabbitmq_exchange` |
| Micronaut Messaging | Java, Kotlin | `@KafkaClient` + `@Topic`, `@RabbitClient` | `@KafkaListener`, `@RabbitListener` | Kafka / RabbitMQ |
| Quarkus / SmallRye | Java, Kotlin | `@Outgoing`, `@Channel` + `Emitter` | `@Incoming` | Kafka / RabbitMQ via `mp.messaging.*` |
| Kafka Streams | Java, Kotlin | `.to`, `.through`, `Produced` | `.stream`, `.table`, `.globalTable`, `Consumed` | `kafka_topic` |
| Spring Cloud Stream | Java, Kotlin | `*-out-*` bindings, `StreamBridge.send` | `*-in-*` bindings | Kafka or RabbitMQ from binder config |
| Native Kafka clients | Java, Kotlin | `KafkaProducer` + `ProducerRecord` | `KafkaConsumer.subscribe(List.of / Arrays.asList / Collections.singleton)` | `kafka_topic` |
| Python Kafka | Python | `confluent_kafka.Producer.produce`, `KafkaProducer.send`, `AIOKafkaProducer.send_and_wait` | `Consumer.subscribe`, `KafkaConsumer(...)` | `kafka_topic` |
| Go Kafka | Go | `kafka.Writer{Topic}`, sarama `ProducerMessage` | `kafka.NewReader`, `ConsumePartition`, `Consume` | `kafka_topic` |
| Node Kafka | JS, TS | kafkajs `producer.send({ topic })` | `consumer.subscribe({ topic \| topics })` | `kafka_topic` |
| Polyglot RabbitMQ | Python, JS/TS, Go | pika/aio-pika `basic_publish`, amqplib `publish` / `sendToQueue`, amqp `Publish` | `basic_consume`, `consume`, `Consume` | `rabbitmq_queue`, `rabbitmq_exchange` |
| NATS / JetStream | Go, Python, JS/TS, Java | `publish`, `request`, `js.publish` | `subscribe`, `js.subscribe` | `nats_subject` |
| AWS SQS / SNS | Python, Java, JS/TS, Go | boto3 / SDK `send_message`, `publish` | `receive_message`, `@SqsListener` | `sqs_queue`, `sns_topic` |
| AsyncAPI 2.x / 3.x | YAML, JSON | `publish` / `send` operations | `subscribe` / `receive` operations | Kafka, RabbitMQ, NATS, SQS, SNS from protocol |

Deep extractors live under `src/crossgraph/extract/messaging/` and run alongside the original Spring/Micronaut/SmallRye Kafka and RabbitMQ extractors. Spring Cloud Stream destinations are read from `application.yml`, `application.yaml`, and `application.properties`. AsyncAPI contracts in `asyncapi.yaml` / `asyncapi.yml` / `asyncapi.json` emit the same shared boundary nodes so contract-first repositories link with code repositories.

### gRPC / Protobuf & GraphQL support

| Stack | Languages | Server / resolver | Client | Graph nodes |
| --- | --- | --- | --- | --- |
| Protocol Buffers | `.proto` (proto2 / proto3) | `service` + `rpc` including `stream` | — | `grpc_service`, `grpc_method` |
| Java / Kotlin gRPC | Java, Kotlin | `@GrpcService`, `*Grpc.*ImplBase`, `*GrpcKt.*CoroutineImplBase`, `@Override` handlers | `@GrpcClient`, `newBlockingStub` / `newFutureStub` / `newStub` | `grpc_method` |
| Go gRPC | Go | `Register<Service>Server`, handler methods | `New<Service>Client`, client RPC calls | `grpc_method` |
| Python gRPC | Python | `add_<Service>Servicer_to_server`, `<Service>Servicer` | `<Service>Stub(channel)` | `grpc_method` |
| JS / TS gRPC | JS, TS | `server.addService`, NestJS `@GrpcMethod` / `@GrpcStreamMethod` | `new <Service>Client`, NestJS `Transport.GRPC` / `getService` | `grpc_method` |
| GraphQL SDL | `.graphql`, `.gql`, `.graphqls` | `type` / `extend type` Query, Mutation, Subscription | operation documents (`query` / `mutation` / `subscription`) | `graphql_operation` |
| Spring GraphQL | Java, Kotlin | `@QueryMapping`, `@MutationMapping`, `@SubscriptionMapping`, `@SchemaMapping` | — | `graphql_operation` |
| Quarkus / SmallRye GraphQL | Java, Kotlin | `@GraphQLApi` + `@Query` / `@Mutation` | — | `graphql_operation` |
| Netflix DGS | Java, Kotlin | `@DgsQuery`, `@DgsMutation`, `@DgsData` | — | `graphql_operation` |
| NestJS GraphQL | JS, TS | `@Query()`, `@Mutation()`, `@Subscription()` | — | `graphql_operation` |
| Apollo / Yoga | JS, TS | `Query` / `Mutation` / `Subscription` resolver maps | `gql` / `graphql` documents, `useQuery`, `useMutation`, `useLazyQuery`, `useSubscription`, `client.query` / `client.mutate` | `graphql_operation` |
| Strawberry / Ariadne / Graphene | Python | `@strawberry.field`, `@query.field`, `resolve_*` | — | `graphql_operation` |

gRPC extractors live under `src/crossgraph/extract/rpc/`. Canonical method nodes are keyed by `<package>.<Service>/<Method>` when a `.proto` package is known, otherwise `<Service>/<Method>`. The linker aliases unpackaged server and client hits onto a unique packaged proto definition so Java, Go, Python, and TypeScript repositories meet on the same `grpc_method`. GraphQL operations are keyed by `<Query|Mutation|Subscription>.<fieldName>` and shared across schema, resolver, and client repositories.

### OpenAPI / Swagger & Frontend / Node.js support

| Stack | Languages | Server / contract | Client | Graph nodes |
| --- | --- | --- | --- | --- |
| OpenAPI 3.x | `openapi.yaml` / `.yml` / `.json` | `servers[].url` + `paths` + `get/post/put/patch/delete/head/options` | — | `http_endpoint` |
| Swagger 2.0 | `swagger.yaml` / `.json` | `basePath` + `paths` + HTTP methods | — | `http_endpoint` |
| NestJS | JS, TS | `@Controller` + `@Get` / `@Post` / `@Put` / `@Patch` / `@Delete` / `@All` | `HttpService.get/post/...` | `http_endpoint`, `http_client_call` |
| NestJS microservices | JS, TS | `@MessagePattern`, `@EventPattern` | `ClientProxy.send` / `.emit` | Kafka, NATS, or RabbitMQ from transport |
| Express | JS, TS | `app.get/post/...`, `router.get/post/...`, `app.use("/prefix", router)` | — | `http_endpoint` |
| Fastify | JS, TS | `fastify.get/post/...`, `fastify.route({ method, url })`, `register(..., { prefix })` | — | `http_endpoint` |
| Hono | JS, TS | `app.get/post/...`, `app.basePath("/...")` | — | `http_endpoint` |
| Next.js App Router | JS, TS | `app/api/**/route.ts` exported `GET` / `POST` / `PUT` / `PATCH` / `DELETE`; `[id]` → `{}` | `fetch` inside route handlers | `http_endpoint` |
| Next.js Pages Router | JS, TS | `pages/api/**/*.ts\|js` with optional `req.method` checks | — | `http_endpoint` |
| Angular `HttpClient` | TS | — | `this.http.get/post/put/patch/delete` | `http_client_call` |
| Axios | JS, TS | — | `axios.get/post/...`, `axios.create({ baseURL })` with same-file or imported constants | `http_client_call` |
| `fetch` / `ky` / `ofetch` / `$fetch` | JS, TS | — | string and template URLs, `method: "POST"` options | `http_client_call` |
| TanStack Query / SWR | JS, TS, TSX | — | `useQuery` / `useMutation` / `useSWR` wrapping `fetch`, Axios, or `http.get` | `http_client_call` |

OpenAPI extractors live in `src/crossgraph/extract/openapi.py`. Node.js and frontend extractors live under `src/crossgraph/extract/web/` and reuse the shared HTTP path helpers so `{id}`, `:id`, `[id]`, and `${id}` normalize to `{}`. Contract files emit `OPENAPI_DEFINES` edges onto `http_endpoint` nodes; the linker then attaches matching backend servers, and frontend / service clients `HTTP_CALLS` those same endpoints. TanStack Query and SWR preserve the calling component or hook as an `HTTP_CALLS` source.

### Python, Go, and .NET backend support

| Stack | Languages | HTTP server | HTTP client | Messaging | DB / SQL |
| --- | --- | --- | --- | --- | --- |
| FastAPI / Starlette | Python | `@app.get/post/...`, `@router.get/post/...`, `APIRouter(prefix=...)`, `app.include_router(..., prefix=...)` | — | — | — |
| Flask | Python | `@app.route`, `@bp.route`, `@app.get/post/...`, `Blueprint(..., url_prefix=...)` | — | — | — |
| Django / DRF | Python | `path()` / `re_path()` in `urls.py`, `router.register(...)`, `@api_view([...])` | — | — | `models.Model` + `class Meta: db_table` |
| Python HTTP clients | Python | — | `requests`, `httpx` (`httpx.get` / `client.get`), `aiohttp` (`session.get`) | — | — |
| Celery | Python | — | — | `@celery.task` / `@shared_task(name=...)`, `.delay` / `.apply_async` / `send_task` | — |
| SQLAlchemy | Python | — | — | — | `__tablename__`, `session.execute(text("..."))` via `sqlglot` |
| Gin | Go | `r.GET/POST/...`, `r.Group("/prefix")` | — | — | — |
| Echo | Go | `e.GET/POST/...`, `e.Group("/prefix")` | — | — | — |
| Fiber | Go | `app.Get/Post/...`, `app.Group("/prefix")` | — | — | — |
| Chi / `net/http` | Go | `r.Get/Post/...`, `r.Route("/prefix", ...)`, `http.HandleFunc`, `mux.HandleFunc("GET /path", ...)` | — | — | — |
| Go HTTP clients | Go | — | `http.Get/Post`, `http.NewRequest` / `NewRequestWithContext`, resty `client.R().Get/Post` | — | — |
| Go DB / ORM | Go | — | — | — | `database/sql` / `sqlx` query strings via `sqlglot`, GORM `TableName()` / `db.Table("...")` |
| ASP.NET Core | C# | `[ApiController]`, `[Route("api/[controller]")]`, `[HttpGet]`…`[HttpDelete]`, Minimal APIs `MapGet` / `MapGroup` | — | — | — |
| C# HTTP clients | C# | — | `HttpClient.GetAsync/PostAsync/PostAsJsonAsync/PutAsync/DeleteAsync/SendAsync`, Refit `[Get]` / `[Post]` | — | — |
| EF Core | C# | — | — | — | `DbSet<T>`, `[Table("...")]`, `ToTable("...")`, `FromSqlRaw` / `ExecuteSqlRaw` via `sqlglot` |
| .NET messaging | C# | — | — | MassTransit `IConsumer<T>` / `Publish<T>` / `Send<T>`, Confluent.Kafka `ProduceAsync` / `Subscribe` | — |

Python, Go, and .NET extractors live under `src/crossgraph/extract/backends/` and reuse the shared HTTP path helpers plus `sqlglot` SQL snippet parsing. `tree-sitter-c-sharp` stays optional: when the grammar is missing, CrossGraph falls back to regex symbol extraction for `.cs` files and still runs the ASP.NET / EF / messaging extractors. Celery task names and MassTransit message types are emitted as RabbitMQ queue boundaries so producers and consumers can meet across repositories.

### Database migrations, schema ORMs, and infrastructure wiring

| Stack | Files | What is extracted | Graph nodes / edges |
| --- | --- | --- | --- |
| Flyway | `V*__*.sql`, `R__*.sql`, `U*__*.sql` | `CREATE TABLE`, `ALTER TABLE`, `DROP TABLE`, `REFERENCES` foreign keys | `db_table`, `SQL_DEFINES`, `SQL_WRITES`, `SQL_REFERENCES` |
| Liquibase XML | `*.xml` with `<databaseChangeLog>` | `<createTable>`, `<addColumn>`, `<dropTable>`, `<addForeignKeyConstraint>`, inline `<sql>` via `sqlglot` | `db_table`, `SQL_DEFINES`, `SQL_REFERENCES` |
| Liquibase YAML / SQL | `databaseChangeLog:` YAML, formatted SQL changelogs | Same change types as XML, including nested column foreign keys | `db_table`, `SQL_DEFINES`, `SQL_REFERENCES` |
| Prisma | `schema.prisma` | `model` + `@@map("table")`, `@relation` and model-typed fields | `db_table`, `SQL_DEFINES`, `SQL_REFERENCES` |
| TypeORM | JS, TS | `@Entity("table_name")` / `@Entity({ name: "table_name" })` | `db_table` |
| Drizzle | JS, TS | `pgTable` / `mysqlTable` / `sqliteTable`, `.references(() => other.col)` | `db_table`, `SQL_REFERENCES` |
| Kubernetes | `Deployment`, `StatefulSet`, `CronJob`, `Job`, `Service`, `Ingress`, `ConfigMap` | Service names, ports, Ingress `path` → `service.name`, container `env` / ConfigMap URLs, Kafka topics, RabbitMQ queues, database URLs | `k8s_service`, `DEPENDS_ON` |
| Helm | `Chart.yaml`, `values.yaml`, `values-*.yaml` | App names, service URLs, topic / queue names | `infra_service`, `DEPENDS_ON` |
| Docker Compose | `docker-compose*.yml`, `compose*.yml` | `services`, `depends_on`, `ports`, `environment` service URLs | `infra_service`, `DEPENDS_ON` |

Migration extractors live in `src/crossgraph/extract/migrations.py`. Kubernetes, Helm, Compose, and properties wiring live in `src/crossgraph/extract/infra.py`. When an HTTP client uses a host, env var, or config key such as `ORDER_SERVICE_URL`, `services.order.url`, or `${ORDER_API}`, the linker resolves that key through K8s / Helm / Compose / properties maps and prefers the matching target repository even if several services expose the same path.

### BPMN 2.0 & DMN workflow support

| Stack | Files / languages | Process / decision model | Code integration | Graph nodes |
| --- | --- | --- | --- | --- |
| Flowable BPMN | `.bpmn`, `.bpmn20.xml` | `process`, `callActivity`, `message` / `signal`, `flowable:class`, `delegateExpression`, `flowable:topic` | Java / Kotlin `JavaDelegate`, `@FlowableExternalWorker`, `runtimeService.startProcessInstanceByKey` | `bpmn_process`, `bpmn_task_topic`, `bpmn_message` |
| Camunda 7 BPMN | `.bpmn`, `.bpmn20.xml` | `camunda:class`, `camunda:delegateExpression`, `camunda:topic`, `camunda:decisionRef` | `@ExternalTaskSubscription`, `externalTaskClient.subscribe` | `bpmn_process`, `bpmn_task_topic` |
| Activiti BPMN | `.bpmn`, `.bpmn20.xml` | `activiti:class`, `activiti:delegateExpression`, `activiti:topic` | `JavaDelegate` / `ActivityBehavior` | `bpmn_process`, `bpmn_task_topic` |
| Camunda 8 / Zeebe | `.bpmn` | `zeebe:taskDefinition`, `zeebe:calledElement`, `zeebe:calledDecision`, `zeebe:subscription` | Java / Kotlin `@JobWorker` / `@ZeebeWorker`, JS `zeebe-node` / `@camunda8/sdk`, Python `pyzeebe`, Go `zeebe-go` | `bpmn_process`, `bpmn_task_topic`, `bpmn_message`, `dmn_decision` |
| DMN 1.1+ | `.dmn`, `.dmn11.xml` | `decision`, `informationRequirement` / `requiredDecision` | Flowable / Camunda `decisionKey` / `evaluateDecisionTableByKey`, Zeebe `decisionId` | `dmn_decision` |

BPMN and DMN extractors live under `src/crossgraph/extract/bpmn/`. Process nodes are keyed by the BPMN `process` `id` (for example `order-fulfillment`). External-task topics and Zeebe job types share `bpmn_task_topic` nodes. `${beanName}` and `${beanName.method(...)}` expressions resolve to Spring bean names, including the default camelCase name derived from the Java / Kotlin class (`OrderPaymentDelegate` → `orderPaymentDelegate`), so a BPMN file in one repository links to the delegate implementation in another.

### Artifact & library dependency support

| Stack | Files | Published artifact | Consumed dependencies | Graph nodes / edges |
| --- | --- | --- | --- | --- |
| Maven | `pom.xml` | `groupId` + `artifactId` (parent `groupId` inherited), `version`, `packaging`, multi-module `<modules>` | `<dependencies>`, `${properties}` interpolation, `<parent>` | `artifact` (`maven:<groupId>:<artifactId>`), `PROVIDES_ARTIFACT`, `DEPENDS_ON_ARTIFACT` |
| Maven BOM | `pom.xml` with `<dependencyManagement>` | BOM / parent POM (`packaging` `pom`, `is_bom`) | `<scope>import</scope>` BOM imports | `IMPORTS_BOM` |
| Gradle | `build.gradle`, `build.gradle.kts`, `settings.gradle(.kts)`, `gradle.properties` | `group` + `rootProject.name` | `implementation` / `api` / `compileOnly` / `runtimeOnly` / `platform` / `enforcedPlatform` | `artifact`, `PROVIDES_ARTIFACT`, `DEPENDS_ON_ARTIFACT`, `IMPORTS_BOM` |
| Gradle version catalog | `gradle/libs.versions.toml` | — | `[libraries]` module coordinates and version refs | `DEPENDS_ON_ARTIFACT` |
| npm / TypeScript | `package.json` | `name`, `version` | `dependencies`, `devDependencies`, `peerDependencies`, `optionalDependencies` | `artifact` (`npm:<name>`), `PROVIDES_ARTIFACT`, `DEPENDS_ON_ARTIFACT` |
| Go modules | `go.mod` | `module <path>` | `require` (single-line and block), `replace` | `artifact` (`go:<modulePath>`), `PROVIDES_ARTIFACT`, `DEPENDS_ON_ARTIFACT` |
| Python | `pyproject.toml` | `[project].name` or `[tool.poetry].name` (PEP 503 normalized) | `[project].dependencies`, optional extras, Poetry dependencies / groups | `artifact` (`pypi:<normalized-name>`), `PROVIDES_ARTIFACT`, `DEPENDS_ON_ARTIFACT` |
| NuGet / .NET | `*.csproj`, `Directory.Packages.props` | `<PackageId>`, `<AssemblyName>`, or project filename | `<PackageReference>`, `<ProjectReference>`, central `<PackageVersion>` | `artifact` (`nuget:<PackageId>`), `PROVIDES_ARTIFACT`, `DEPENDS_ON_ARTIFACT` |

Artifact extractors live in `src/crossgraph/extract/artifacts.py` with parsers under `src/crossgraph/extract/dependencies/`. Shared `artifact` nodes use canonical coordinates so a library published by one repository meets every consumer. The linker marks artifacts `internal: true` when a workspace repository `PROVIDES_ARTIFACT` that coordinate, records third-party packages as `internal: false`, and adds repository-level `DEPENDS_ON` edges for internal libraries. Changing a shared library such as `common-dto` or `platform-bom` therefore shows up in `list_boundaries`, `trace_cross_repo`, and `blast_radius` for every consuming service. Incremental scans re-extract modified manifests and refresh those artifact edges.

### SOAP / WSDL / XSD & Avro / JSON Schema support

| Stack | Files / languages | Contract / server | Client | Graph nodes |
| --- | --- | --- | --- | --- |
| WSDL 1.1 / 2.0 | `.wsdl` | `<definitions>` `targetNamespace`, `<service>`, `<portType>` / `<interface>`, `<operation>`, `<soap:operation soapAction>`, `<wsdl:import>` | — | `soap_operation` |
| XSD | `.xsd`, embedded `<xs:schema>` | `targetNamespace`, top-level `<element>`, `<complexType>`, `<simpleType>`, `<xsd:import>` / `<xsd:include>` | — | `schema_type` (`xsd:<targetNamespace>:<typeName>`) |
| JAX-WS / Jakarta XML Web Services | Java, Kotlin | `@WebService` + `@WebMethod(operationName, action)` | `@WebServiceClient`, `Service.create(...)` | `soap_operation` |
| Spring-WS | Java, Kotlin | `@Endpoint` + `@PayloadRoot(namespace, localPart)`, `@SoapAction` | `WebServiceTemplate.marshalSendAndReceive` / `sendSourceAndReceive` | `soap_operation` |
| Apache CXF | Java, Kotlin | JAX-WS annotations on CXF endpoints | JAX-WS / CXF client proxies | `soap_operation` |
| .NET WCF | C# | `[ServiceContract]` + `[OperationContract]` | `ClientBase<T>` / channel calls | `soap_operation` |
| Avro schema | `.avsc` | `record` / `enum` / `fixed`, `name`, `namespace`, nested field type refs | — | `schema_type` (`avro:<namespace>.<name>`) |
| Avro IDL | `.avdl` | `protocol`, `record` | — | `schema_type` |
| JSON Schema | `*.schema.json`, JSON with `$schema` | Draft-04 / 07 / 2019-09 / 2020-12 `$id` / `title`, `properties`, `$ref` | — | `schema_type` (`jsonschema:<id_or_title>`) |
| Avro codegen / Kafka | Java, Kotlin, Python, TS, Go | generated DTO / `SpecificRecord` class names | Kafka / RabbitMQ producers and consumers that reference the record | `SCHEMA_USES` |

Contract extractors live under `src/crossgraph/extract/contracts/` (`soap.py`, `schemas.py`). SOAP operations are keyed by `<service_or_portType>/<operation>` when a WSDL port type or JAX-WS / WCF service name is known, otherwise `{namespace}<localPart>` for Spring-WS payload roots. The linker aliases `{namespace}<localPart>`, request-element names, and `soapAction` values onto the unique WSDL definition so contract, server, and client repositories meet on the same `soap_operation`. Avro and JSON Schema nodes use canonical keys, and code that imports generated records — especially Kafka producers and consumers — emits `SCHEMA_USES` so changing an `.avsc` file shows downstream topics and repositories in `blast_radius`.

### NoSQL, Cache & Object Storage support

| Stack | Languages | Read | Write / publish | Graph nodes |
| --- | --- | --- | --- | --- |
| Spring Redis / Cache | Java, Kotlin | `RedisTemplate` / `StringRedisTemplate` `opsForValue().get`, `opsForHash().get`, `@Cacheable` | `opsForValue().set`, `opsForHash().put`, `delete`, `convertAndSend`, `@CachePut`, `@CacheEvict` | `redis_key` |
| Redisson | Java, Kotlin | `getBucket`, `getMap` | bucket / map mutations, `getTopic` publish | `redis_key` |
| Lettuce / Jedis | Java, Kotlin | `get` | `set`, `publish`, `subscribe` | `redis_key` |
| redis-py / redis.asyncio | Python | `get`, `hget`, `xread` | `set`, `hset`, `delete`, `publish`, `subscribe`, `xadd` | `redis_key` |
| ioredis / node-redis | JS, TS | `get`, `hget` | `set`, `hset`, `del`, `publish`, `subscribe` | `redis_key` |
| go-redis | Go | `Get`, `HGet` | `Set`, `HSet`, `Publish`, `Subscribe` | `redis_key` |
| StackExchange.Redis | C# | `StringGet`, `HashGet` | `StringSet`, `HashSet`, `KeyDelete`, `Publish`, `Subscribe` | `redis_key` |
| Spring Data MongoDB | Java, Kotlin | `@Document(collection=...)`, `mongoTemplate.find`, `getCollection` | `mongoTemplate.save` / `insert` / `updateFirst` / `remove` | `mongo_collection` |
| pymongo / Motor | Python | `db["collection"].find`, `get_collection` | `insert_one`, `update_one`, `delete_one` | `mongo_collection` |
| Mongoose / native driver | JS, TS | `mongoose.model(..., "collection")`, `@Schema({ collection })`, `db.collection` | model writes on the same collection | `mongo_collection` |
| mongo-go-driver | Go | `db.Collection("...")` | collection writes | `mongo_collection` |
| MongoDB C# driver | C# | `GetCollection<T>("...")` | collection writes | `mongo_collection` |
| Spring Data Elasticsearch | Java, Kotlin | `@Document(indexName=...)`, `search` with `.index("...")` | `index` / `update` / `delete` | `elasticsearch_index` |
| elasticsearch-py | Python | `es.search(index="...")` | `es.index` / `update` / `delete` | `elasticsearch_index` |
| Elasticsearch JS client | JS, TS | `client.search({ index })` | `client.index` / `update` / `delete` | `elasticsearch_index` |
| go-elasticsearch | Go | `es.Search(es.Search.WithIndex("..."))` | `es.Index("...", ...)` | `elasticsearch_index` |
| AWS SDK v2 S3 | Java, Kotlin | `GetObjectRequest.builder().bucket("...")` | `PutObjectRequest` / `DeleteObjectRequest` | `s3_bucket` |
| boto3 S3 | Python | `get_object`, `download_file` | `put_object`, `upload_file` | `s3_bucket` |
| AWS SDK v3 S3 | JS, TS | `GetObjectCommand({ Bucket })` | `PutObjectCommand` / `DeleteObjectCommand` | `s3_bucket` |
| AWS SDK v2 S3 | Go | `&s3.GetObjectInput{Bucket: aws.String("...")}` | `&s3.PutObjectInput{Bucket: ...}` | `s3_bucket` |
| AWS SDK for .NET S3 | C# | `GetObjectRequest { BucketName = "..." }` | `PutObjectRequest { BucketName = "..." }` | `s3_bucket` |

Datastore extractors live under `src/crossgraph/extract/datastores/` (`redis.py`, `mongo.py`, `elasticsearch.py`, `s3.py`). Redis keys normalize interpolated or concatenated segments to `{}` (`"order:" + id`, `` `order:${id}` ``, and `f"order:{id}"` all become `order:{}`) so readers and writers meet across repositories. Pub/sub channels are keyed as `channel:<name>`. Shared collection, index, and bucket names use the literal identifier from annotations or client calls. These four boundary kinds are visible in `list_boundaries`, `trace_cross_repo`, and `blast_radius`.

### Optional SCIP index import

CrossGraph can ingest standard Sourcegraph **SCIP** (`.scip` protobuf) indexes produced by compiler-backed indexers. Runtime import does not require `scip-java`, `scip-typescript`, `scip-go`, `scip-python`, or any other SCIP binary: CrossGraph decodes the protobuf payload itself and stores `scip_symbol` nodes plus `SCIP_DEFINES`, `SCIP_REFERENCES`, and `SCIP_IMPLEMENTS` edges. Canonical symbols drop the package version so a definition in one repository still matches references after a patch or minor bump. Imported edges carry `source: "scip"` so agents can tell compiler-verified hops from heuristic extractors.

Generate indexes with the usual SCIP tools, then import them:

```bash
# Java / Kotlin / Scala
scip-java index --output shared-dto.scip

# TypeScript / JavaScript
scip-typescript index --output frontend.scip

# Go
scip-go --output order-service.scip

# Python
scip-python index --output inventory.scip --project-name inventory

uv run crossgraph scan
uv run crossgraph import-scip ./shared-dto.scip --repo shared-dto
uv run crossgraph import-scip ./indexes --repo order-service
uv run crossgraph import-scip ./indexes
```

`import-scip` is idempotent per repository: re-importing replaces that repo's previous SCIP nodes and edges and leaves Tree-sitter symbols and other boundary data in place. A directory of `<repo>.scip` files imports each stem as the repository name. `crossgraph scan` also ingests configured indexes automatically:

```yaml
name: commerce-demo
repos:
  - name: shared-dto
    path: ./shared-dto
    scip_index: ./indexes/shared-dto.scip
  - name: order-service
    path: ./order-service
    scip_index: ./indexes/order-service.scip
database:
  url: sqlite:///./.crossgraph/graph.db
```

SCIP symbols appear in `search_symbols`, `list_boundaries`, `trace_cross_repo`, and `blast_radius`. Streamable HTTP also accepts `POST /import-scip` with `{"path": "./indexes/shared-dto.scip", "repo": "shared-dto"}` or an empty body to import every configured `scip_index`.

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
    scip_index: ./indexes/order-service.scip
  - name: inventory-service
    path: ./inventory-service
database:
  url: sqlite:///./.crossgraph/graph.db
```

Scan, search, and inspect impact:

```bash
uv run crossgraph scan
uv run crossgraph scan --full
uv run crossgraph scan --repo order-service --repo frontend
uv run crossgraph import-scip ./indexes/order-service.scip --repo order-service
uv run crossgraph search OrderController
uv run crossgraph impact orders
uv run crossgraph impact-diff --repo order-service --git-ref HEAD~1..HEAD
uv run crossgraph orphans --kind topic --kind http_endpoint
uv run crossgraph explain-flow "POST /orders" --target order-events
```

The first `crossgraph scan` indexes every configured repository and records per-repo `last_commit_sha` plus per-file `content_sha256` / `mtime` in SQLite or PostgreSQL. Later scans are incremental:

- Git repositories use `git diff --name-status <last_commit_sha>..HEAD` and `git status --porcelain`, falling back to content hashes after a force-push, shallow clone, or missing commit.
- Non-git folders compare SHA-256 hashes.
- Unchanged files are skipped. Added or modified files are re-extracted after the previous nodes and edges for that file are removed. Deleted files drop their symbols, boundaries, and stale cross-repo edges.
- Cross-repo linking is recomputed from the current boundary nodes so `HTTP_CALLS`, messaging, OpenAPI, infra, BPMN, artifact, SOAP, schema, Redis, MongoDB, Elasticsearch, S3, and SCIP links stay consistent. Configured `scip_index` files are re-imported after the scan.

`--full` rebuilds the graph from scratch. `--repo <name>` (repeatable) reindexes only the named repositories. Scan output includes `repos_scanned`, `files_added`, `files_modified`, `files_deleted`, `files_unchanged`, `duration_ms`, and `incremental`.

Ready-made fixtures live in `tests/fixtures/multi-repo`, `tests/fixtures/jvm-multi-repo`, `tests/fixtures/messaging-multi-repo`, `tests/fixtures/rpc-multi-repo`, `tests/fixtures/web-multi-repo`, `tests/fixtures/backends-multi-repo`, `tests/fixtures/infra-multi-repo`, `tests/fixtures/bpmn-multi-repo`, `tests/fixtures/artifacts-multi-repo`, `tests/fixtures/contracts-multi-repo`, `tests/fixtures/datastores-multi-repo`, and `tests/fixtures/agent-tools-multi-repo`.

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

The MCP endpoint is `http://<host>:8000/mcp`. Health checks are available at `/health` and `/ready`. Streamable HTTP also exposes `POST /reindex`, `POST /import-scip`, and `POST /webhooks/git`.

### Incremental reindex and Git webhooks

`POST /reindex` triggers an incremental scan. Optional JSON body: `{"repos": ["order-service"], "full": false}`. Concurrent requests are serialized.

`POST /webhooks/git` accepts GitHub (`X-GitHub-Event: push`) and GitLab (`X-Gitlab-Event: Push Hook`) payloads, matches `repository.name` / `project.name` against `crossgraph.yaml`, and incrementally reindexes that repository.

Set `CROSSGRAPH_WEBHOOK_SECRET` to require credentials:

- `/reindex`: `Authorization: Bearer <secret>` or `X-Crossgraph-Token: <secret>`
- GitHub: `X-Hub-Signature-256` HMAC-SHA256 of the raw body
- GitLab: `X-Gitlab-Token: <secret>`

```bash
export CROSSGRAPH_WEBHOOK_SECRET=replace-me
uv run crossgraph serve --transport streamable-http --host 0.0.0.0 --port 8000
curl -X POST http://127.0.0.1:8000/reindex \
  -H "Authorization: Bearer replace-me" \
  -H "Content-Type: application/json" \
  -d '{"full": false}'
```

When the server is started with `--readonly`, `/reindex` and `/webhooks/git` return `403` because the snapshot cannot be mutated.

### MCP tools

| Tool | Purpose |
| --- | --- |
| `list_repos` | Indexed repositories and counts |
| `search_symbols` | Search symbols and related nodes |
| `get_symbol_context` | Node, file, neighbors, and edges |
| `list_boundaries` | HTTP, OpenAPI, SQL, Kafka, RabbitMQ, NATS, SQS, SNS, gRPC, GraphQL, Kubernetes, infra, BPMN, DMN, artifact, SOAP, schema, Redis, MongoDB, Elasticsearch, S3, and SCIP boundaries |
| `trace_cross_repo` | Cross-repo hops from a node |
| `blast_radius` | Downstream/upstream impact across repos |
| `impact_of_diff` | Blast radius of a git diff, changed files, or git ref |
| `find_orphan_boundaries` | Dangling topics, unresolved clients, unused datastores, unimplemented workflow tasks, unused schemas |
| `explain_flow` | End-to-end hops, Mermaid diagram, and narrative for a boundary or path |

### Agent-first query tools

These tools are designed so a coding agent can answer impact, hygiene, and flow questions in one call.

`impact_of_diff` accepts `repo` plus one of `diff` (unified `git diff` text), `changed_files`, or `git_ref` (for example `HEAD~1..HEAD` when the repository path is on disk). It maps changed files and hunk line ranges onto graph nodes, then walks the cross-repo blast radius up to `max_depth` (default 3). The result includes `touched_boundaries`, `impacted_repos` with files, boundary names, edge types, hop count, and risk (`high` for contracts, schemas, topics, tables, BPMN, and artifacts; `medium` for HTTP, gRPC, cache, and storage; `low` for internal-only changes), plus `recommended_checks` and a one-paragraph `summary`.

```bash
uv run crossgraph impact-diff --repo order-service --changed-file src/main/java/com/example/orders/OrderEvents.java
uv run crossgraph impact-diff --repo order-service --diff ./change.diff
```

`find_orphan_boundaries` scans for asymmetric boundaries: topics with producers and no consumers, consumers with no producers, HTTP/gRPC/GraphQL/SOAP clients with no handler, uncalled endpoints, write-only or read-only tables and datastores, unimplemented BPMN/DMN tasks, and schemas with zero consumers. Optional `repo` and `kinds` filters narrow the scan. CLI: `crossgraph orphans`.

```bash
uv run crossgraph orphans
uv run crossgraph orphans --repo order-service --kind topic --kind s3_bucket
```

`explain_flow` starts from a boundary name, symbol, endpoint such as `POST /orders`, topic, BPMN process key, or node ID. Optional `target` switches from downstream/upstream/both traversal to shortest-path search. The payload includes ordered `hops`, `repos_involved`, a `flowchart LR` `mermaid` diagram, and a plain-text `narrative`.

```bash
uv run crossgraph explain-flow "POST /orders"
uv run crossgraph explain-flow createOrder --target order-archive --direction downstream
```


## Storage

- **SQLite** is the default. CrossGraph enables WAL mode, indexed lookups, and FTS5 search.
- Incremental scans persist `scan_repos` (`last_commit_sha`, `last_scanned_at`) and `file_hashes` (`content_sha256`, `mtime`). Existing databases pick up these tables automatically.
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
