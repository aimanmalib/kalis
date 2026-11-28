# 0016. The image builds without a package index

Status: accepted, 2026-11-28

## Context

Condense builds the transform image from the Git repository on its own builders. We do not know whether those builders reach
PyPI, and a slow or failed download during the owner's install session would cost the session. The first Dockerfile installed
`uv` from PyPI and then ran `uv sync`, so it needed the network twice.

## Decision

- Every runtime wheel lives in `deploy/vendor/` (Linux x86_64, CPython 3.12; about 8 MB, the largest is `confluent-kafka`).
- `deploy/requirements.txt` is exported from `uv.lock` with sha256 hashes. The Dockerfile installs with
  `pip install --no-index --find-links /tmp/vendor --require-hashes --only-binary=:all:` into `/opt/venv`; no `uv` in the image.
- `tools/vendor_wheels.py` refreshes both files from the lock; `--check` (and `tests/test_offline_build.py`) fail when a pin
  has no wheel, a wheel is not in the lock, or its hash differs.
- `deploy/` is outside the build context except these two paths (`.dockerignore`), so the folder stays inside the existing
  file scope and the host's deploy scripts do not enter the image.
- Licences of the vendored wheels: MIT, BSD-3-Clause, Apache-2.0 and PSF-2.0 (listed in `docs/CONDENSE.md`).

## Consequences

Any change to `uv.lock` must be followed by `tools/vendor_wheels.py`; the test catches a forgotten refresh. An arm64 builder
would need its own wheels. Undo: `git revert` restores the `uv sync` Dockerfile.
