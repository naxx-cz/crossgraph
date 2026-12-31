"""Markdown blast-radius comments for pull requests."""

from __future__ import annotations

from collections import defaultdict
from typing import Any
from urllib.parse import quote

from crossgraph.evidence import format_site
from crossgraph.models import BOUNDARY_EDGES, INTRA_REPO_EDGES
from crossgraph.query.compact import CHARS_PER_TOKEN, DEFAULT_TOKEN_BUDGET, resolve_token_budget
from crossgraph.store import GraphStore

COMMENT_MARKER = "<!-- crossgraph-blast-radius -->"
DEFAULT_MAX_ITEMS = 25
RISK_ORDER = {"high": 0, "medium": 1, "low": 2}
KIND_HEADINGS = {
    "http_endpoint": "HTTP endpoints",
    "http_client_call": "HTTP client calls",
    "kafka_topic": "Kafka topics",
    "jms_destination": "JMS destinations",
    "db_table": "SQL tables",
    "scheduled_job": "Scheduled jobs",
    "k8s_service": "Kubernetes services",
    "infra_service": "Infrastructure services",
    "rabbitmq_queue": "RabbitMQ queues",
    "rabbitmq_exchange": "RabbitMQ exchanges",
    "nats_subject": "NATS subjects",
    "sqs_queue": "SQS queues",
    "sns_topic": "SNS topics",
    "grpc_service": "gRPC services",
    "grpc_method": "gRPC methods",
    "graphql_operation": "GraphQL operations",
}
KIND_ORDER = {kind: index for index, kind in enumerate(KIND_HEADINGS)}
FEATURED_KINDS = (
    "http_endpoint",
    "http_client_call",
    "kafka_topic",
    "db_table",
    "k8s_service",
)


def estimate_markdown_tokens(text: str) -> int:
    return max(1, (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN)


def enrich_impact(store: GraphStore, impact: dict[str, Any]) -> dict[str, Any]:
    """Attach confidence, matching rule, and evidence to impact-diff boundaries."""
    if impact.get("error"):
        return dict(impact)
    enriched = dict(impact)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for kind, items in (impact.get("touched_boundaries") or {}).items():
        grouped[kind] = [_enrich_boundary(store, item) for item in items]
    enriched["touched_boundaries"] = grouped
    return enriched


def render_comment(
    impact: dict[str, Any],
    *,
    token_budget: int | None = None,
    max_items: int | None = None,
    link_context: dict[str, Any] | None = None,
) -> str:
    """Render one sticky Markdown comment from an impact-diff payload."""
    budget = resolve_token_budget(
        token_budget if token_budget is not None else DEFAULT_TOKEN_BUDGET
    )
    limit = DEFAULT_MAX_ITEMS if max_items is None else max(1, int(max_items))
    context = link_context or {}
    if impact.get("error"):
        return _finalize_comment(
            [
                COMMENT_MARKER,
                "## CrossGraph blast radius",
                "",
                f"CrossGraph could not compute impact: {impact['error']}",
            ],
            omitted=0,
            budget=budget,
        )

    origin = str(impact.get("repo") or "repository")
    changed = [
        str(item.get("path")) for item in impact.get("changed_files") or [] if item.get("path")
    ]
    boundaries = _boundary_rows(impact)
    repos = _repo_rows(impact, origin)
    selected_boundaries, selected_repos, omitted = _select_items(boundaries, repos, limit)

    def build(
        boundary_rows: list[dict[str, Any]], repo_rows: list[dict[str, Any]], omitted_count: int
    ) -> str:
        lines = [
            COMMENT_MARKER,
            "## CrossGraph blast radius",
            "",
            str(impact.get("summary") or f"Change in `{origin}`."),
            "",
            f"Origin repository: `{origin}`",
        ]
        if changed:
            shown = ", ".join(f"`{path}`" for path in changed[:8])
            extra = f" ({len(changed) - 8} more files)" if len(changed) > 8 else ""
            lines.append(f"Changed files: {shown}{extra}")
        downstream = [item for item in repos if item["repo"] != origin]
        high = [item["repo"] for item in downstream if item.get("risk") == "high"]
        medium = [item["repo"] for item in downstream if item.get("risk") == "medium"]
        if high:
            lines.append("High-risk repositories: " + ", ".join(f"`{name}`" for name in high))
        elif medium:
            lines.append("Medium-risk repositories: " + ", ".join(f"`{name}`" for name in medium))

        if not boundary_rows and not repo_rows:
            if not omitted_count:
                lines.extend(["", "No cross-repo boundaries were found in this diff."])
            return _finalize_comment(lines, omitted=omitted_count, budget=budget)

        if boundary_rows:
            lines.extend(["", "### Affected boundaries"])
            by_kind: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for item in boundary_rows:
                by_kind[str(item.get("kind") or "boundary")].append(item)
            for kind in sorted(by_kind, key=lambda value: (KIND_ORDER.get(value, 50), value)):
                heading = KIND_HEADINGS.get(kind, kind.replace("_", " "))
                lines.extend(["", f"#### {heading}"])
                for item in by_kind[kind]:
                    lines.extend(_render_boundary(item, context))

        if repo_rows:
            lines.extend(["", "### Impact by repository"])
            for item in repo_rows:
                lines.extend(_render_repo(item, origin))
        return _finalize_comment(lines, omitted=omitted_count, budget=budget)

    body = build(selected_boundaries, selected_repos, omitted)
    while estimate_markdown_tokens(body) > budget and (selected_boundaries or selected_repos):
        if selected_repos:
            selected_repos.pop()
        elif selected_boundaries:
            selected_boundaries.pop()
        omitted += 1
        body = build(selected_boundaries, selected_repos, omitted)
    return body


def highest_risk(impact: dict[str, Any]) -> str | None:
    risks = [
        str(item.get("risk")) for item in impact.get("impacted_repos") or [] if item.get("risk")
    ]
    if not risks:
        return None
    return sorted(risks, key=lambda value: RISK_ORDER.get(value, 9))[0]


def exceeds_fail_on(impact: dict[str, Any], fail_on: str | None) -> bool:
    threshold = (fail_on or "").strip().lower()
    if not threshold:
        return False
    if threshold not in RISK_ORDER:
        raise ValueError("fail-on must be high, medium, low, or empty")
    current = highest_risk(impact)
    if current is None:
        return False
    return RISK_ORDER[current] <= RISK_ORDER[threshold]


def _enrich_boundary(store: GraphStore, item: dict[str, Any]) -> dict[str, Any]:
    payload = dict(item)
    node_id = str(item.get("id") or "")
    node = store.get_node(node_id) if node_id else None
    if node is not None:
        payload.setdefault("kind", str(node.kind))
        payload.setdefault("name", node.name)
        if node.repo:
            payload["repo"] = node.repo
        if node.path:
            payload["path"] = node.path
        if node.start_line is not None:
            payload["line"] = node.start_line
    outgoing, incoming = store.neighbors(node_id) if node_id else ([], [])
    edges: list[dict[str, Any]] = []
    sites: list[dict[str, Any]] = []
    best_confidence: float | None = None
    best_rule: str | None = None
    for edge in (*outgoing, *incoming):
        if edge.kind in INTRA_REPO_EDGES:
            continue
        if edge.kind not in BOUNDARY_EDGES and str(edge.kind) not in {
            "DEPENDS_ON",
            "DEPENDS_ON_ARTIFACT",
        }:
            continue
        record = {
            "kind": str(edge.kind),
            "rule": edge.rule,
            "confidence": edge.confidence,
            "evidence": list(edge.evidence or []),
        }
        edges.append(record)
        if edge.confidence is not None and (
            best_confidence is None or edge.confidence > best_confidence
        ):
            best_confidence = float(edge.confidence)
            best_rule = edge.rule
        for site in edge.evidence or []:
            if isinstance(site, dict):
                sites.append(site)
    if node is not None and (node.repo or node.path):
        sites.append(
            {
                "role": "boundary",
                "repo": node.repo,
                "path": node.path,
                "line": node.start_line,
                "name": node.name,
                "kind": str(node.kind),
            }
        )
    payload["edges"] = edges
    payload["evidence_sites"] = _dedupe_sites(sites)
    if best_confidence is not None:
        payload["confidence"] = best_confidence
    if best_rule:
        payload["rule"] = best_rule
    repos = sorted(
        {str(site.get("repo")) for site in payload["evidence_sites"] if site.get("repo")}
    )
    if repos:
        payload["repos"] = repos
    return payload


def _boundary_rows(impact: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for kind, items in (impact.get("touched_boundaries") or {}).items():
        for item in items:
            row = dict(item)
            row["kind"] = row.get("kind") or kind
            rows.append(row)
    rows.sort(
        key=lambda item: (
            0 if item.get("kind") in FEATURED_KINDS else 1,
            KIND_ORDER.get(str(item.get("kind")), 50),
            0 if item.get("line_overlap") else 1,
            -(float(item["confidence"]) if item.get("confidence") is not None else 0.0),
            str(item.get("name") or ""),
        )
    )
    return rows


def _repo_rows(impact: dict[str, Any], origin: str) -> list[dict[str, Any]]:
    rows = [dict(item) for item in impact.get("impacted_repos") or [] if item.get("repo")]
    rows.sort(
        key=lambda item: (
            0 if item.get("repo") == origin else 1,
            RISK_ORDER.get(str(item.get("risk")), 9),
            int(item.get("distance") or 0),
            str(item.get("repo") or ""),
        )
    )
    return rows


def _select_items(
    boundaries: list[dict[str, Any]],
    repos: list[dict[str, Any]],
    max_items: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    selected_boundaries: list[dict[str, Any]] = []
    selected_repos: list[dict[str, Any]] = []
    remaining = max_items
    for item in boundaries:
        if remaining <= 0:
            break
        selected_boundaries.append(item)
        remaining -= 1
    for item in repos:
        if remaining <= 0:
            break
        selected_repos.append(item)
        remaining -= 1
    omitted = (len(boundaries) - len(selected_boundaries)) + (len(repos) - len(selected_repos))
    return selected_boundaries, selected_repos, omitted


def _render_boundary(item: dict[str, Any], context: dict[str, Any]) -> list[str]:
    name = str(item.get("name") or item.get("id") or "boundary")
    bits = [f"- `{name}`"]
    if item.get("confidence") is not None:
        bits.append(f"confidence {float(item['confidence']):.2f}")
    if item.get("rule"):
        bits.append(f"rule `{item['rule']}`")
    lines = [" — ".join(bits)]
    sites = item.get("evidence_sites") or []
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for site in sites:
        if not (site.get("path") or site.get("file") or site.get("repo")):
            continue
        grouped[str(site.get("repo") or "shared")].append(site)
    if not grouped and (item.get("path") or item.get("repo")):
        grouped[str(item.get("repo") or "shared")].append(item)
    for repo in sorted(grouped):
        rendered = []
        for site in grouped[repo][:6]:
            rendered.append(
                _format_site(site, context, default_repo=None if repo == "shared" else repo)
            )
        rendered = [value for value in rendered if value]
        if rendered:
            lines.append(f"  - `{repo}`: " + "; ".join(rendered))
    return lines


def _render_repo(item: dict[str, Any], origin: str) -> list[str]:
    repo = str(item.get("repo"))
    risk = str(item.get("risk") or "low")
    distance = int(item.get("distance") or 0)
    label = "origin" if repo == origin else f"hop {distance}"
    lines = ["", f"#### `{repo}` ({risk}, {label})"]
    boundaries = [str(name) for name in item.get("boundaries") or [] if name]
    files = [str(path) for path in item.get("files") or [] if path]
    if boundaries:
        shown = ", ".join(f"`{name}`" for name in boundaries[:8])
        extra = f" ({len(boundaries) - 8} more)" if len(boundaries) > 8 else ""
        lines.append(f"- Boundaries: {shown}{extra}")
    if files:
        shown = ", ".join(f"`{path}`" for path in files[:8])
        extra = f" ({len(files) - 8} more)" if len(files) > 8 else ""
        lines.append(f"- Files: {shown}{extra}")
    if not boundaries and not files:
        lines.append("- No additional files or boundaries were recorded.")
    return lines


def _format_site(
    site: dict[str, Any], context: dict[str, Any], *, default_repo: str | None
) -> str | None:
    path = site.get("path") or site.get("file")
    line = site.get("line")
    repo = site.get("repo") or default_repo
    label = format_site({**site, "repo": None, "path": path, "file": path, "line": line})
    if not label:
        name = site.get("name")
        return f"`{name}`" if name else None
    url = _blob_url(
        context, repo=str(repo) if repo else None, path=str(path) if path else None, line=line
    )
    if url:
        return f"[`{label}`]({url})"
    return f"`{label}`"


def _blob_url(
    context: dict[str, Any],
    *,
    repo: str | None,
    path: str | None,
    line: Any,
) -> str | None:
    if not path:
        return None
    server = str(context.get("server_url") or "https://github.com").rstrip("/")
    origin_repo = str(context.get("origin_repo") or "")
    github_repo = str(context.get("github_repository") or "")
    head_sha = str(context.get("head_sha") or "")
    prefixes = context.get("path_prefixes") or {}
    mapped = (context.get("repo_github") or {}).get(repo or "")
    target_repo = mapped or (
        github_repo if repo in {None, "", origin_repo} or repo == origin_repo else ""
    )
    sha = str((context.get("repo_shas") or {}).get(repo or "") or "")
    if not sha and (not repo or repo == origin_repo):
        sha = head_sha
    if not target_repo or not sha:
        return None
    prefix = str(prefixes.get(repo or "", prefixes.get(origin_repo, "")) or "")
    blob_path = "/".join(part for part in (prefix.strip("/"), path.lstrip("/")) if part)
    encoded = "/".join(quote(segment, safe="") for segment in blob_path.split("/"))
    anchor = f"#L{int(line)}" if isinstance(line, int) else ""
    return f"{server}/{target_repo}/blob/{sha}/{encoded}{anchor}"


def _finalize_comment(lines: list[str], *, omitted: int, budget: int) -> str:
    body = list(lines)
    if omitted:
        noun = "item" if omitted == 1 else "items"
        body.extend(["", f"{omitted} more {noun} omitted to stay within the comment budget."])
    body.extend(
        [
            "",
            f"_Generated by CrossGraph impact-diff. Token budget: {budget}._",
        ]
    )
    return "\n".join(body).rstrip() + "\n"


def _dedupe_sites(sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for site in sites:
        key = (
            site.get("repo"),
            site.get("path") or site.get("file"),
            site.get("line"),
            site.get("name"),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(site)
    return unique
