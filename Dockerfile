# syntax=docker/dockerfile:1.7

FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src

RUN uv sync --frozen --no-dev --no-editable


FROM python:3.12-slim AS runtime

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin crossgraph

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY src ./src
COPY README.md LICENSE ./

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    CROSSGRAPH_DB_URL=sqlite:////data/graph.db

RUN mkdir -p /data /workspace && chown -R crossgraph:crossgraph /data /workspace /app

USER crossgraph

EXPOSE 8000

VOLUME ["/data", "/workspace"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"

ENTRYPOINT ["crossgraph"]
CMD ["serve", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8000", "--db-url", "sqlite:////data/graph.db"]
