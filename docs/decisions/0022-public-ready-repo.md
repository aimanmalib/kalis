# 0022. Getting the repository ready to go public

Date: 2026-11-28 · Status: accepted · Slice: PJ8

## Context

The repository goes public when the owner submits. The pre-submission review listed what a stranger would trip over: the
kit message map was still marked as an assumption, `docs/MEASURED.md` printed config hashes from an older config, four
empty house templates sat in `docs/hantar/`, and comments and docs pointed at internal plan sections ("PRD 4.4", "Jalan A")
that are not in the repository. The house check that opens entry repositories also refuses while agent working notes
(`CLAUDE.md`, `NEXT.md`) are tracked.

## Decision

- `config/kit-map.json` follows ten real messages read from the Condense data simulator topic (`tools/kit_sample.py`, saved
  as `tests/fixtures/kit-samples.jsonl`): `vehicleId`, `timestamp` in seconds, `location.lat/lon`, `speed`, `ignition` as
  `on`/`off`. Words that mean true or false are listed per field in the map (`true`, `false`), so the adapter reads no
  vocabulary of its own. `assumed` is `false`. The kit sends no heading or sequence number; those fields stay empty.
- `docs/MEASURED.md` is regenerated; only the two hash prefixes changed, every number is the same. A test now fails when the
  printed prefixes do not match the config files.
- The four templates are removed. Internal plan references become plain words or ADR references.
- `CLAUDE.md` and `NEXT.md` stay on the build host but are no longer tracked (`.gitignore`). Their history stays in git.
- `repo_awam_perlu` in the house `hantar.json` stays `false` for now. With `true`, the house submission gate fails for as
  long as the repository is private, and the house only opens it once the entry is marked submitted, so every remaining
  slice would fail its gate. It flips to `true` in P4b once the owner has made the repository public. The repository
  description, topics and homepage (`gh repo edit`) are not set by the builder: the project instructions forbid
  `gh repo edit`, so they are left to the owner; PJ9 adds them to the owner's submission page.
- Canonical numbers for the house number check (`entri.py angka`): trip distance error (Kalis, naive, target) and final
  alert latency p50 (Kalis, naive), each with its source file.

## Undo

`git revert` of the slice commit. `config/kit-map.json` can be reverted on its own if the kit format changes.
