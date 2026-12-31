"""Unified multi-repo graph model."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class NodeKind(StrEnum):
    REPOSITORY = "repository"
    FILE = "file"
    SYMBOL = "symbol"
    HTTP_ENDPOINT = "http_endpoint"
    HTTP_CLIENT_CALL = "http_client_call"
    DB_TABLE = "db_table"
    SCHEDULED_JOB = "scheduled_job"
    KAFKA_TOPIC = "kafka_topic"
    JMS_DESTINATION = "jms_destination"
    RABBITMQ_QUEUE = "rabbitmq_queue"
    RABBITMQ_EXCHANGE = "rabbitmq_exchange"
    NATS_SUBJECT = "nats_subject"
    SQS_QUEUE = "sqs_queue"
    SNS_TOPIC = "sns_topic"
    GRPC_SERVICE = "grpc_service"
    GRPC_METHOD = "grpc_method"
    GRAPHQL_OPERATION = "graphql_operation"
    K8S_SERVICE = "k8s_service"
    INFRA_SERVICE = "infra_service"
    BPMN_PROCESS = "bpmn_process"
    BPMN_TASK_TOPIC = "bpmn_task_topic"
    BPMN_MESSAGE = "bpmn_message"
    DMN_DECISION = "dmn_decision"
    ARTIFACT = "artifact"
    SOAP_OPERATION = "soap_operation"
    SCHEMA_TYPE = "schema_type"
    REDIS_KEY = "redis_key"
    MONGO_COLLECTION = "mongo_collection"
    ELASTICSEARCH_INDEX = "elasticsearch_index"
    S3_BUCKET = "s3_bucket"
    SCIP_SYMBOL = "scip_symbol"


class SymbolKind(StrEnum):
    CLASS = "class"
    INTERFACE = "interface"
    FUNCTION = "function"
    METHOD = "method"


class EdgeKind(StrEnum):
    CONTAINS = "CONTAINS"
    DEFINES = "DEFINES"
    CALLS = "CALLS"
    IMPORTS = "IMPORTS"
    INHERITS = "INHERITS"
    HTTP_CALLS = "HTTP_CALLS"
    SQL_READS = "SQL_READS"
    SQL_WRITES = "SQL_WRITES"
    SCHEDULES = "SCHEDULES"
    KAFKA_PRODUCES = "KAFKA_PRODUCES"
    KAFKA_CONSUMES = "KAFKA_CONSUMES"
    JMS_SENDS = "JMS_SENDS"
    JMS_CONSUMES = "JMS_CONSUMES"
    RABBITMQ_PUBLISHES = "RABBITMQ_PUBLISHES"
    RABBITMQ_CONSUMES = "RABBITMQ_CONSUMES"
    NATS_PUBLISHES = "NATS_PUBLISHES"
    NATS_CONSUMES = "NATS_CONSUMES"
    SQS_SENDS = "SQS_SENDS"
    SQS_CONSUMES = "SQS_CONSUMES"
    SNS_PUBLISHES = "SNS_PUBLISHES"
    GRPC_DEFINES = "GRPC_DEFINES"
    GRPC_IMPLEMENTS = "GRPC_IMPLEMENTS"
    GRPC_CALLS = "GRPC_CALLS"
    GRAPHQL_DEFINES = "GRAPHQL_DEFINES"
    GRAPHQL_RESOLVES = "GRAPHQL_RESOLVES"
    GRAPHQL_CALLS = "GRAPHQL_CALLS"
    OPENAPI_DEFINES = "OPENAPI_DEFINES"
    SQL_DEFINES = "SQL_DEFINES"
    SQL_REFERENCES = "SQL_REFERENCES"
    DEPENDS_ON = "DEPENDS_ON"
    BPMN_DEFINES = "BPMN_DEFINES"
    BPMN_CALLS_PROCESS = "BPMN_CALLS_PROCESS"
    BPMN_DELEGATES_TO = "BPMN_DELEGATES_TO"
    BPMN_PUBLISHES_TASK = "BPMN_PUBLISHES_TASK"
    BPMN_HANDLES_TASK = "BPMN_HANDLES_TASK"
    BPMN_STARTS_PROCESS = "BPMN_STARTS_PROCESS"
    BPMN_SENDS_MESSAGE = "BPMN_SENDS_MESSAGE"
    BPMN_RECEIVES_MESSAGE = "BPMN_RECEIVES_MESSAGE"
    DMN_DEFINES = "DMN_DEFINES"
    DMN_EVALUATES = "DMN_EVALUATES"
    PROVIDES_ARTIFACT = "PROVIDES_ARTIFACT"
    DEPENDS_ON_ARTIFACT = "DEPENDS_ON_ARTIFACT"
    IMPORTS_BOM = "IMPORTS_BOM"
    SOAP_DEFINES = "SOAP_DEFINES"
    SOAP_IMPLEMENTS = "SOAP_IMPLEMENTS"
    SOAP_CALLS = "SOAP_CALLS"
    SCHEMA_DEFINES = "SCHEMA_DEFINES"
    SCHEMA_USES = "SCHEMA_USES"
    REDIS_READS = "REDIS_READS"
    REDIS_WRITES = "REDIS_WRITES"
    REDIS_PUBLISHES = "REDIS_PUBLISHES"
    REDIS_SUBSCRIBES = "REDIS_SUBSCRIBES"
    MONGO_READS = "MONGO_READS"
    MONGO_WRITES = "MONGO_WRITES"
    ELASTICSEARCH_READS = "ELASTICSEARCH_READS"
    ELASTICSEARCH_WRITES = "ELASTICSEARCH_WRITES"
    S3_READS = "S3_READS"
    S3_WRITES = "S3_WRITES"
    SCIP_DEFINES = "SCIP_DEFINES"
    SCIP_REFERENCES = "SCIP_REFERENCES"
    SCIP_IMPLEMENTS = "SCIP_IMPLEMENTS"


INTRA_REPO_EDGES = frozenset(
    {
        EdgeKind.CONTAINS,
        EdgeKind.DEFINES,
        EdgeKind.CALLS,
        EdgeKind.IMPORTS,
        EdgeKind.INHERITS,
    }
)

BOUNDARY_EDGES = frozenset(
    {
        EdgeKind.HTTP_CALLS,
        EdgeKind.SQL_READS,
        EdgeKind.SQL_WRITES,
        EdgeKind.SCHEDULES,
        EdgeKind.KAFKA_PRODUCES,
        EdgeKind.KAFKA_CONSUMES,
        EdgeKind.JMS_SENDS,
        EdgeKind.JMS_CONSUMES,
        EdgeKind.RABBITMQ_PUBLISHES,
        EdgeKind.RABBITMQ_CONSUMES,
        EdgeKind.NATS_PUBLISHES,
        EdgeKind.NATS_CONSUMES,
        EdgeKind.SQS_SENDS,
        EdgeKind.SQS_CONSUMES,
        EdgeKind.SNS_PUBLISHES,
        EdgeKind.GRPC_DEFINES,
        EdgeKind.GRPC_IMPLEMENTS,
        EdgeKind.GRPC_CALLS,
        EdgeKind.GRAPHQL_DEFINES,
        EdgeKind.GRAPHQL_RESOLVES,
        EdgeKind.GRAPHQL_CALLS,
        EdgeKind.OPENAPI_DEFINES,
        EdgeKind.SQL_DEFINES,
        EdgeKind.SQL_REFERENCES,
        EdgeKind.DEPENDS_ON,
        EdgeKind.BPMN_DEFINES,
        EdgeKind.BPMN_CALLS_PROCESS,
        EdgeKind.BPMN_DELEGATES_TO,
        EdgeKind.BPMN_PUBLISHES_TASK,
        EdgeKind.BPMN_HANDLES_TASK,
        EdgeKind.BPMN_STARTS_PROCESS,
        EdgeKind.BPMN_SENDS_MESSAGE,
        EdgeKind.BPMN_RECEIVES_MESSAGE,
        EdgeKind.DMN_DEFINES,
        EdgeKind.DMN_EVALUATES,
        EdgeKind.PROVIDES_ARTIFACT,
        EdgeKind.DEPENDS_ON_ARTIFACT,
        EdgeKind.IMPORTS_BOM,
        EdgeKind.SOAP_DEFINES,
        EdgeKind.SOAP_IMPLEMENTS,
        EdgeKind.SOAP_CALLS,
        EdgeKind.SCHEMA_DEFINES,
        EdgeKind.SCHEMA_USES,
        EdgeKind.REDIS_READS,
        EdgeKind.REDIS_WRITES,
        EdgeKind.REDIS_PUBLISHES,
        EdgeKind.REDIS_SUBSCRIBES,
        EdgeKind.MONGO_READS,
        EdgeKind.MONGO_WRITES,
        EdgeKind.ELASTICSEARCH_READS,
        EdgeKind.ELASTICSEARCH_WRITES,
        EdgeKind.S3_READS,
        EdgeKind.S3_WRITES,
        EdgeKind.SCIP_DEFINES,
        EdgeKind.SCIP_REFERENCES,
        EdgeKind.SCIP_IMPLEMENTS,
    }
)

SHARED_BOUNDARY_KINDS = frozenset(
    {
        NodeKind.DB_TABLE,
        NodeKind.KAFKA_TOPIC,
        NodeKind.JMS_DESTINATION,
        NodeKind.RABBITMQ_QUEUE,
        NodeKind.RABBITMQ_EXCHANGE,
        NodeKind.NATS_SUBJECT,
        NodeKind.SQS_QUEUE,
        NodeKind.SNS_TOPIC,
        NodeKind.GRPC_SERVICE,
        NodeKind.GRPC_METHOD,
        NodeKind.GRAPHQL_OPERATION,
        NodeKind.K8S_SERVICE,
        NodeKind.INFRA_SERVICE,
        NodeKind.BPMN_PROCESS,
        NodeKind.BPMN_TASK_TOPIC,
        NodeKind.BPMN_MESSAGE,
        NodeKind.DMN_DECISION,
        NodeKind.ARTIFACT,
        NodeKind.SOAP_OPERATION,
        NodeKind.SCHEMA_TYPE,
        NodeKind.REDIS_KEY,
        NodeKind.MONGO_COLLECTION,
        NodeKind.ELASTICSEARCH_INDEX,
        NodeKind.S3_BUCKET,
        NodeKind.SCIP_SYMBOL,
    }
)


@dataclass(slots=True)
class Node:
    id: str
    kind: NodeKind
    name: str
    qualified_name: str
    repo: str | None = None
    path: str | None = None
    language: str | None = None
    symbol_kind: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = str(self.kind)
        return data


@dataclass(slots=True)
class Edge:
    src: str
    dst: str
    kind: EdgeKind
    extra: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    rule: str | None = None
    evidence: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "src": self.src,
            "dst": self.dst,
            "kind": str(self.kind),
            "extra": self.extra,
        }
        if self.confidence is not None:
            payload["confidence"] = self.confidence
        if self.rule:
            payload["rule"] = self.rule
        if self.evidence:
            payload["evidence"] = self.evidence
        return payload

    @property
    def key(self) -> tuple[str, str, str, str]:
        discriminator = ""
        if self.extra.get("unresolved"):
            discriminator = str(self.extra.get("import") or self.extra.get("callee") or "")
        elif self.extra.get("routing_key"):
            discriminator = str(self.extra.get("routing_key"))
        elif self.extra.get("scope"):
            discriminator = str(self.extra.get("scope"))
        elif self.extra.get("scip_range"):
            discriminator = str(self.extra.get("scip_range"))
        elif self.extra.get("source") == "scip" and self.extra.get("repo"):
            discriminator = str(self.extra.get("repo"))
        return (self.src, self.dst, str(self.kind), discriminator)


@dataclass
class Graph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: dict[tuple[str, str, str, str], Edge] = field(default_factory=dict)

    def add_node(self, node: Node) -> Node:
        existing = self.nodes.get(node.id)
        if existing is None:
            self.nodes[node.id] = node
            return node
        # Merge extra metadata from later extractors without dropping identity.
        merged = {**existing.extra, **node.extra}
        if existing.kind == NodeKind.ARTIFACT:
            merged["is_bom"] = bool(existing.extra.get("is_bom") or node.extra.get("is_bom"))
            if existing.extra.get("internal") or node.extra.get("internal"):
                merged["internal"] = True
        existing.extra = merged
        if not existing.path and node.path:
            existing.path = node.path
        if not existing.repo and node.repo:
            existing.repo = node.repo
        if existing.start_line is None and node.start_line is not None:
            existing.start_line = node.start_line
            existing.end_line = node.end_line
        return existing

    def add_edge(self, edge: Edge) -> None:
        if edge.src not in self.nodes or edge.dst not in self.nodes:
            return
        self.edges.setdefault(edge.key, edge)

    def node_list(self) -> list[Node]:
        return list(self.nodes.values())

    def edge_list(self) -> list[Edge]:
        return list(self.edges.values())
