"""Redis, MongoDB, Elasticsearch, and S3 boundary extractors."""

from crossgraph.extract.datastores.extract import extract_datastores

__all__ = ["extract_datastores"]
