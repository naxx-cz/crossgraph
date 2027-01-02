# Changelog

## Unreleased

## [0.7.1](https://github.com/naxx-cz/crossgraph/compare/v0.7.0...v0.7.1) (2027-01-01)


### Documentation

* add TensorBlock MCP Index badge ([#57](https://github.com/naxx-cz/crossgraph/issues/57)) ([9ed0c43](https://github.com/naxx-cz/crossgraph/commit/9ed0c43872207e850b2a7965ee3c9de78e34228a))

## [0.7.0](https://github.com/naxx-cz/crossgraph/compare/v0.6.1...v0.7.0) (2026-12-31)


### Features

* add Jakarta EE JAX-RS, servlet, JMS and EJB timer extraction ([#56](https://github.com/naxx-cz/crossgraph/issues/56)) ([bc5b920](https://github.com/naxx-cz/crossgraph/commit/bc5b920207630edf447707d8e3dfbe4fe806a288))
* add Micronaut HTTP, messaging and data extraction ([#54](https://github.com/naxx-cz/crossgraph/issues/54)) ([eb8ab84](https://github.com/naxx-cz/crossgraph/commit/eb8ab842c9e19526e6150670dc827ece8a1e6db6))
* add Quarkus REST, messaging and Panache extraction ([#55](https://github.com/naxx-cz/crossgraph/issues/55)) ([631d254](https://github.com/naxx-cz/crossgraph/commit/631d254968a2f323a23628badefd64cb6b3c1dd4))
* complete Spring JPA, JDBC and scheduling extraction ([#53](https://github.com/naxx-cz/crossgraph/issues/53)) ([17b3686](https://github.com/naxx-cz/crossgraph/commit/17b368639313edcc917ad009dc61ee782c5699b7))
* complete Spring Kafka, JMS and RabbitMQ extraction ([#52](https://github.com/naxx-cz/crossgraph/issues/52)) ([785cefc](https://github.com/naxx-cz/crossgraph/commit/785cefc7fddb65c424e74b9f8937f75df1b1f286))
* complete Spring web and OpenFeign HTTP extraction ([#50](https://github.com/naxx-cz/crossgraph/issues/50)) ([e292126](https://github.com/naxx-cz/crossgraph/commit/e2921264b53eab3b151b4a903f2afe933afaa5f1))

## [0.6.1](https://github.com/naxx-cz/crossgraph/compare/v0.6.0...v0.6.1) (2026-12-31)


### Documentation

* add agent skills for local checks and releases ([#43](https://github.com/naxx-cz/crossgraph/issues/43)) ([1a3cdbf](https://github.com/naxx-cz/crossgraph/commit/1a3cdbf1a99372ab746a2e9042008ed6d9072875))

## [0.6.0](https://github.com/naxx-cz/crossgraph/compare/v0.5.0...v0.6.0) (2026-12-30)


### Features

* add read-only JSON API for graph browsing ([#38](https://github.com/naxx-cz/crossgraph/issues/38)) ([0b16231](https://github.com/naxx-cz/crossgraph/commit/0b16231076ddc9a8a05dad610bb80700b26e56fa))
* add read-only web UI for repos and dependency graph ([#40](https://github.com/naxx-cz/crossgraph/issues/40)) ([92551ab](https://github.com/naxx-cz/crossgraph/commit/92551aba316461edb4fb22c0dcaa13611d226324))

## [0.5.0](https://github.com/naxx-cz/crossgraph/compare/v0.4.1...v0.5.0) (2026-12-30)


### Features

* add CLI --version and actionable config errors ([#35](https://github.com/naxx-cz/crossgraph/issues/35)) ([456a8ea](https://github.com/naxx-cz/crossgraph/commit/456a8eaa779ffbcf5ccf8add7a9313c5db46d9f1))
* add opt-in bearer auth for the HTTP MCP surface ([#37](https://github.com/naxx-cz/crossgraph/issues/37)) ([a98a157](https://github.com/naxx-cz/crossgraph/commit/a98a1570a26b05faec508e94475f394c6bd42f3e))

## [0.4.1](https://github.com/naxx-cz/crossgraph/compare/v0.4.0...v0.4.1) (2026-12-30)


### Bug Fixes

* link newly added SQL migrations to consuming services ([#31](https://github.com/naxx-cz/crossgraph/issues/31)) ([0fe2b46](https://github.com/naxx-cz/crossgraph/commit/0fe2b4609d0ae86081392d3b2682cb48711701b5))


### Performance Improvements

* relink only affected edges after incremental scans ([#34](https://github.com/naxx-cz/crossgraph/issues/34)) ([a7087be](https://github.com/naxx-cz/crossgraph/commit/a7087be611b7a83fa7b66673a235e5a8c5633a56))

## [0.4.0](https://github.com/naxx-cz/crossgraph/compare/v0.3.0...v0.4.0) (2026-12-30)


### Features

* export blast-radius and impact-diff subgraphs as Mermaid and HTML ([3ca2fb1](https://github.com/naxx-cz/crossgraph/commit/3ca2fb19667e22a276c954c7f32d240793e7ae20))

## [0.3.0](https://github.com/naxx-cz/crossgraph/compare/v0.2.0...v0.3.0) (2026-12-30)


### Features

* add GitHub Action for PR blast radius comments ([#24](https://github.com/naxx-cz/crossgraph/issues/24)) ([5f7322c](https://github.com/naxx-cz/crossgraph/commit/5f7322c865a54db9434797e29229247e88cee4b6))

## 0.2.0 - 2026-12-29

### Added

- Cross-repo edges persist a matching `rule`, `confidence` score, and source `evidence` (file path and line, on both sides when available). MCP tools summarize evidence by default; pass `include_evidence=true` for the full list. CLI query JSON includes the complete evidence records. (#21)
- Opening a database created before this change adds `confidence`, `rule`, and `evidence` columns on `edges` (`schema_version` 2). (#21)
- Packaging metadata, console entry point, and `python -m crossgraph` support for installing from PyPI and running with `uvx crossgraph`. (#20)
- GitHub Actions workflow `.github/workflows/publish-pypi.yml` publishes the wheel and sdist to PyPI with Trusted Publishing (GitHub OIDC) when a GitHub release is published. (#20)
- `server.json` lists the PyPI package (`crossgraph`, runtime `uvx`) alongside the GHCR OCI image. (#20)

### Fixed

- `explain_flow` no longer labels a shared Kafka topic with a neighboring consumer or producer repository, and intra-repo continuation no longer stitches unrelated symbols, clients, manifests, or migration files inside one repository. (#21)
- `find_orphan_boundaries` no longer reports class-level Spring `@RequestMapping` phantoms, Go `http.Get` client calls extracted as endpoints, concrete path segments that match `{}` route params, or RabbitMQ exchanges whose bound queues are consumed. (#21)

### Changed

- Kubernetes samples now live only in `deploy/kubernetes/`. The legacy `deploy/k8s/` tree (port 8000) was removed so docs and manifests share one source of truth on port 8080. (#20)
- MCP tool responses are compact and token-budgeted. The default budget is 4000 estimated tokens (`CROSSGRAPH_MCP_TOKEN_BUDGET` overrides the default). Every tool accepts optional `token_budget` (clamped to 256–32000). (#19)
- MCP payloads drop null/empty fields, repeated node copies, and verbose nesting. Highest-impact items are returned first. (#19)
- When a response is truncated, it includes `truncated: true`, `omitted` counts, and a `hint` explaining how to get more (`token_budget`, depth, or a narrower filter). (#19)
- CLI commands still print the full query JSON. Only MCP tool results use the compact budgeted shape. (#19)

#### MCP response shape changes

- `list_repos`, `search_symbols`, and `list_boundaries` now return an object `{items, total, truncated, token_budget, estimated_tokens}` instead of a bare array.
- `blast_radius` no longer repeats full nodes under `by_repo` and `by_kind`. Use `nodes` plus `affected_repos`.
- `trace_cross_repo` hops now reference node ids (`src` / `dst`) instead of embedding full node objects. Local `CONTAINS` / `DEFINES` edges are omitted.
- `get_symbol_context` neighbors are compact `{id, kind, name, repo}` records.
- `find_orphan_boundaries` items keep `file` / `line` / `reason` and drop the duplicated `locations` array. Extra sites, when present, appear in `also_at`. Full `counts` are preserved even if item lists are truncated.
- `explain_flow` returns compact hops, a short `summary`, and a compact Mermaid diagram. The step-by-step `narrative` is included when `token_budget` is at least 8000.
- `impact_of_diff` omits unchanged null hunk metadata, drops file nodes already listed in `changed_files`, and ranks `impacted_repos` with the origin repo first, then by risk and hop distance.
- Boundary edges in MCP results include `confidence`, `rule`, and summarized `evidence`. Full evidence objects are returned when `include_evidence=true`.
