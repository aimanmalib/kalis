# One image, five roles: MODE=generator|inject|correct|naive|web (PRD 4.8). Built once; Condense runs it three times.
# Kafka settings and secrets are runtime environment only (docs/CONDENSE.md); nothing secret is copied in.
# The build needs no package index: every runtime wheel is in deploy/vendor, pinned with sha256 in
# deploy/requirements.txt (exported from uv.lock by tools/vendor_wheels.py). See docs/decisions/0016-offline-image-build.md.
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH=/opt/venv/bin:$PATH

# Dependencies first (locked, hash-checked, no network), so code changes reuse this layer.
COPY deploy/requirements.txt /tmp/requirements.txt
COPY deploy/vendor /tmp/vendor
RUN python -m venv /opt/venv && \
    pip install --no-cache-dir --no-index --find-links /tmp/vendor --require-hashes --only-binary=:all: \
        -r /tmp/requirements.txt && \
    rm -rf /tmp/vendor /tmp/requirements.txt && \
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
