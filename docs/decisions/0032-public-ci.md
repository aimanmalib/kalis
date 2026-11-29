# 0032. Public CI on GitHub Actions for the fast suite

Status: accepted, 2026-11-29.

## Context

The README listed "No public CI" under Limitations: tests ran only on the build host before each commit. Once the repository
is public, a judge can see a check on every commit if a workflow runs the suite on GitHub's runners. Before adding it, the
fast suite was run in a fresh clone with an empty home directory (`env -i`, only `uv` on the path): 223 passed, so it does
not depend on files of the build host. Every Hypothesis test already sets `deadline=None`, so a slower runner does not make
them fail.

## Decision

- `.github/workflows/ci.yml` runs `uv sync --frozen` and `uv run --frozen pytest -q -m "not io and not pelayar"` on pushes to
  `main`, on pull requests and by hand, with read-only permissions and a 15-minute limit.
- Tests marked `io` (a throwaway Redpanda broker) and `pelayar` (a browser) stay on the build host; the README says so.
- The README gets a CI badge and drops "No public CI" from Limitations.

## Undo

Delete `.github/workflows/ci.yml`, the badge and the README sentence; put the Limitations line back.
