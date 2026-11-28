# One image, five roles: MODE=generator|inject|correct|naive|web (PRD 4.8). Built once; Condense runs it three times.
# Kafka settings and secrets are runtime environment only (docs/CONDENSE.md); nothing secret is copied in.
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH

RUN pip install --no-cache-dir uv==0.12.5

# Dependencies first (locked), so code changes reuse this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project && \
    useradd --system --uid 10001 --no-create-home kalis && \
    mkdir /data && chown kalis /data

COPY kalis ./kalis
COPY config ./config
COPY static ./static

USER kalis

# /data: the dashboard's snapshot folder (a named volume in deploy/compose.yaml copies this owner on first use).
# The dashboard (MODE=web) listens here; the transform modes open no port.
EXPOSE 8000

CMD ["python", "-m", "kalis"]
