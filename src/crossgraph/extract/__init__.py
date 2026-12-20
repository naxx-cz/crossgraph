"""Extraction plugins for languages, frameworks, SQL, messaging, gRPC, GraphQL, OpenAPI, web, backends, migrations, infrastructure, BPMN, DMN, build artifacts, and SOAP / Avro / JSON Schema contracts."""

from crossgraph.extract.pipeline import extract_file, extract_repository

__all__ = ["extract_file", "extract_repository"]
