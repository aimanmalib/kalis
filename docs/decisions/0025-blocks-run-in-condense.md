# 0025: The five blocks run in Condense; the host live run is the fallback

Date: 2026-11-29 · Status: accepted

## Context

Until the install, the demo ran its generator, injector, corrector, naive pipeline and relay as containers on our host against
the team's topics (ADR 0011). On 29 Nov 2026 (07:00 to 08:40 MYT) the install was done: three applications built from this
repository and published in the workspace, deployed as five blocks (`kalis-gen` Input Connector, `kalis-inject`,
`kalis-correct`, `kalis-naive` Transforms, `kalis-relay` Output Connector), next to the workspace's own simulator. The
pipeline list read six Running, none in Error. The host run was stopped at 07:47 MYT, and the dashboard kept receiving posts
from the relay in Condense.

## Decision

- `config/web.json` `blocks_on` is `condense`: the Data path strip, the README and `docs/architecture.svg` say the blocks run in
  Condense and only the dashboard runs on our host.
- `deploy/live.sh` stays in the repository as the fallback, and stays stopped. Starting it while the blocks run in Condense
  would put two fleets on the same topics.
- After this deploy the dashboard snapshot (`kalis-state`) is emptied, so the counts and the rolling window hold only records
  the blocks in Condense produced.
- The install changed one fact in the AI disclosure: a Claude Code session, on the owner's instruction, published the
  applications and deployed the blocks. README and `AI_USAGE.md` say so.

## Undo

If the blocks in Condense stop: `bash deploy/live.sh start`, set `blocks_on` back to `host`, rerun
`tools/architecture_svg.py`, deploy. `git revert` of this slice restores the old text.
