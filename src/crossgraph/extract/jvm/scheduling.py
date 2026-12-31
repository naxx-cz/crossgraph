"""Spring scheduling, ShedLock, and Quartz job extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.jvm.config import load_application_properties, resolve_placeholders
from crossgraph.extract.sql import extract_sql_snippets
from crossgraph.ids import file_id, scheduled_job_id
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

SCHEDULED = re.compile(r"""@Scheduled\s*\(\s*(?P<args>[^)]*)\)""")
EJB_SCHEDULE = re.compile(r"""@Schedule(?!d)\s*(?:\(\s*(?P<args>[^)]*)\))?""")
SCHEDULER_LOCK = re.compile(
    r"""@SchedulerLock\s*\(\s*(?:(?:name|value)\s*=\s*)?[\"'](?P<name>[^\"']+)[\"']"""
)
QUARTZ_JOB = re.compile(
    r"""(?:JobBuilder\s*\.\s*newJob\s*\(\s*(?P<job>[A-Za-z_][\w.]*)\s*\.\s*class|implements\s+Job\b)"""
)
METHOD_AFTER = re.compile(
    r"""(?:public|protected|private|static|\s)+[\w.<>,\[\]?]+\s+(?P<name>[A-Za-z_][\w]*)\s*\("""
)
NAMED_ARG = re.compile(
    r"""(?P<key>cron|every|fixedRate|fixedDelay|fixedRateString|fixedDelayString)\s*=\s*(?:[\"'](?P<value>[^\"']+)[\"']|(?P<bare>[^,\"'\s]+))"""
)
EJB_NAMED_ARG = re.compile(
    r"""(?P<key>second|minute|hour|dayOfMonth|month|dayOfWeek|year|timezone|info)\s*=\s*(?:[\"'](?P<value>[^\"']+)[\"']|(?P<bare>[^,\"'\s]+))"""
)
SQL_LITERAL = re.compile(
    r"""[\"'](?P<sql>(?:SELECT|INSERT|UPDATE|DELETE)\b[^\"']+)[\"']""", re.IGNORECASE
)
SEND_LITERAL = re.compile(
    r"""\.\s*(?:send|convertAndSend|sendDefault)\s*\(\s*[\"'](?P<target>[^\"']+)[\"']"""
)


def extract_spring_scheduling(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in {"java", "kotlin"}:
        return result
    source = ctx.source
    if not any(
        token in source
        for token in ("@Scheduled", "@Schedule", "@SchedulerLock", "org.quartz", "implements Job")
    ):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    properties = load_application_properties(ctx.repo_root)
    jobs: list[tuple[str, int, dict[str, str], str]] = []

    for match in SCHEDULED.finditer(source):
        args = match.group("args")
        method = _following_method(source, match.end())
        name = method or f"scheduled_{match.start()}"
        extra = {"framework": _scheduling_framework(source)}
        for named in NAMED_ARG.finditer(args):
            extra[named.group("key")] = resolve_placeholders(
                named.group("value") or named.group("bare") or "", properties
            )
        body = _method_body(source, match.end())
        jobs.append((name, source[: match.start()].count("\n") + 1, extra, body))

    for match in EJB_SCHEDULE.finditer(source):
        args = match.group("args") or ""
        method = _following_method(source, match.end())
        name = method or f"ejb_schedule_{match.start()}"
        extra = {"framework": "ejb-timer"}
        for named in EJB_NAMED_ARG.finditer(args):
            extra[named.group("key")] = resolve_placeholders(
                named.group("value") or named.group("bare") or "", properties
            )
        body = _method_body(source, match.end())
        jobs.append((name, source[: match.start()].count("\n") + 1, extra, body))

    for match in SCHEDULER_LOCK.finditer(source):
        name = resolve_placeholders(match.group("name"), properties)
        body = _method_body(source, match.end())
        jobs.append(
            (
                name,
                source[: match.start()].count("\n") + 1,
                {"framework": "shedlock", "lock": name},
                body,
            )
        )

    for match in QUARTZ_JOB.finditer(source):
        job = (match.group("job") or "").split(".")[-1]
        if not job:
            class_match = re.search(r"\bclass\s+([A-Za-z_][\w]*)", source)
            job = class_match.group(1) if class_match else "quartz-job"
        jobs.append(
            (
                job,
                source[: match.start()].count("\n") + 1,
                {"framework": "quartz"},
                source[match.end() : match.end() + 400],
            )
        )

    seen: set[str] = set()
    for name, line, extra, body in jobs:
        node_id = scheduled_job_id(ctx.repo, name)
        if node_id in seen:
            continue
        seen.add(node_id)
        node = Node(
            id=node_id,
            kind=NodeKind.SCHEDULED_JOB,
            name=name,
            qualified_name=f"{ctx.repo}:{name}",
            repo=ctx.repo,
            path=ctx.relative_path,
            language=ctx.language,
            start_line=line,
            extra=extra,
        )
        result.nodes.append(node)
        result.edges.append(
            Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra={"line": line})
        )
        result.edges.append(
            Edge(src=owner, dst=node.id, kind=EdgeKind.SCHEDULES, extra={"line": line})
        )
        snippets = [(match.group("sql"), line) for match in SQL_LITERAL.finditer(body)]
        if snippets:
            sql_extraction = extract_sql_snippets(ctx, snippets)
            result.nodes.extend(sql_extraction.nodes)
            for edge in sql_extraction.edges:
                result.edges.append(
                    Edge(
                        src=node.id,
                        dst=edge.dst,
                        kind=edge.kind,
                        extra={**edge.extra, "via": "scheduled-job"},
                    )
                )
        for match in SEND_LITERAL.finditer(body):
            # Messaging extractors already attach file-level produce edges; keep the
            # destination as evidence on the job without inventing a second topic model.
            node.extra.setdefault("targets", [])
            targets = node.extra["targets"]
            if isinstance(targets, list) and match.group("target") not in targets:
                targets.append(match.group("target"))
    return result


def _scheduling_framework(source: str) -> str:
    if "io.quarkus.scheduler" in source:
        return "quarkus-scheduler"
    if "io.micronaut.scheduling" in source:
        return "micronaut-scheduling"
    return "spring-scheduling"


def _following_method(source: str, index: int) -> str:
    match = METHOD_AFTER.search(source[index : index + 240])
    return match.group("name") if match else ""


def _method_body(source: str, index: int) -> str:
    brace = source.find("{", index)
    if brace < 0:
        return source[index : index + 400]
    depth = 0
    for cursor in range(brace, min(len(source), brace + 2000)):
        if source[cursor] == "{":
            depth += 1
        elif source[cursor] == "}":
            depth -= 1
            if depth == 0:
                return source[brace : cursor + 1]
    return source[brace : brace + 2000]
