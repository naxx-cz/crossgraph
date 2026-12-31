# syntax=docker/dockerfile:1.7

FROM python:3.15-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src

RUN uv sync --frozen --no-dev --no-editable


FROM python:3.15-slim AS runtime

LABEL io.modelcontextprotocol.server.name="io.github.naxx-cz/crossgraph"

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory '*' \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin crossgraph

WORKDIR /workspace

COPY --from=builder /app/.venv /app/.venv
COPY src /app/src
COPY README.md LICENSE /app/
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    CROSSGRAPH_DB_URL=sqlite:////data/graph.db

RUN chmod 0755 /usr/local/bin/docker-entrypoint.sh \
    && mkdir -p /data /workspace /workspace/repos /workspace/scip \
    && chown -R crossgraph:crossgraph /data /workspace /app \
    && /usr/local/bin/python -m pip uninstall -y pip

USER crossgraph

EXPOSE 8080

VOLUME ["/data", "/workspace"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')"

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["serve", "--transport", "http", "--host", "0.0.0.0", "--port", "8080", "--workspace", "/workspace"]
