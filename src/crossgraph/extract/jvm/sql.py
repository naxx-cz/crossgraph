"""JVM SQL snippet discovery for Spring Data, JDBC, MyBatis, JPA, and Helidon."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.sql import extract_sql_snippets

SQL_ANNOTATIONS = re.compile(
    r"""@(?:Query|Select|Insert|Update|Delete|NamedQuery)\s*\(\s*(?:(?:value|query|sql)\s*=\s*)?(?:\"\"\"(?P<block>[\s\S]*?)\"\"\"|[\"'](?P<sql>[^\"']+)[\"'])""",
)
JDBC_CALL = re.compile(
    r"""(?:namedParameterJdbcTemplate|NamedParameterJdbcTemplate|jdbcTemplate|JdbcTemplate|jdbcClient|JdbcClient|entityManager|EntityManager|dbClient|DbClient)"""
    r"""\s*\.\s*(?:query|queryForObject|queryForList|update|sql|createNativeQuery|createQuery|createDmlStatement|dml|execute)\s*\(\s*(?:\"\"\"(?P<block>[\s\S]*?)\"\"\"|[\"'](?P<sql>[^\"']+)[\"'])""",
)
HELIDON_SQL = re.compile(
    r"""\.\s*(?:query|createQuery|createDmlStatement|dml)\s*\(\s*[\"'](?P<sql>[^\"']+)[\"']""",
)
NAMED_QUERY_BLOCK = re.compile(
    r"""@NamedQuery\s*\(\s*[^)]*query\s*=\s*[\"'](?P<sql>[^\"']+)[\"']""",
)
MYBATIS_PARAM = re.compile(r"[#$]\{[^}]+\}")
JPA_PARAM = re.compile(r":[A-Za-z_][\w]*")


def extract_jvm_sql(ctx: FileContext) -> Extraction:
    if ctx.language not in {"java", "kotlin"}:
        return Extraction()
    snippets: list[tuple[str, int]] = []
    source = ctx.source
    patterns = [SQL_ANNOTATIONS, JDBC_CALL, NAMED_QUERY_BLOCK]
    if "DbClient" in source or "dbClient" in source or "io.helidon.dbclient" in source:
        patterns.append(HELIDON_SQL)
    for pattern in patterns:
        for match in pattern.finditer(source):
            sql = _sanitize_sql(match.group("sql") or match.groupdict().get("block") or "")
            line = source[: match.start()].count("\n") + 1
            snippets.append((sql, line))
    return extract_sql_snippets(ctx, snippets)


def _sanitize_sql(sql: str) -> str:
    cleaned = MYBATIS_PARAM.sub("?", sql)
    cleaned = JPA_PARAM.sub("?", cleaned)
    return cleaned
