# How AI was used in Kalis

Kalis was built during Configure 2026 (28 to 29 Nov 2026) by one person working with an AI coding assistant. This file says who did what, so judges and readers can weigh the work fairly.

## Who did what

| Part | Done by |
|---|---|
| The idea and the written plan | Drafted with Claude before the build window; chosen and approved by the owner, Aiman Malib. No code existed before the window opened |
| The product decisions and what is submitted | The owner |
| Code, tests, configuration and deployment scripts | Claude Code (an AI coding assistant, Anthropic models), under the owner's direction |
| Documents in this repository (README, ADRs, measurement report, install page) | Claude Code, reviewed against the plan |
| Dashboard design | Claude Code, following the owner's measured design preferences |
| Installing the pipeline in the Condense workspace, the Condense screenshots | A Claude Code session, on the owner's instruction: it built and published the three applications, deployed the five blocks, filled their password settings with a script that read them from files on our host, and took the screenshots. None of the passwords or tokens appears in that session's transcript or in the build logs (checked by searching them for each value) |
| Making the repository public and uploading the video (unlisted) | A Claude Code session, on the owner's instruction |
| Asking Condense's Vapr assistant for the current pipeline details (read only) and recording a block's Logs tab | A Claude Code session, during the owner's session before submission |
| Submitting the entry | A Claude Code session, on the owner's written instruction to fill every field and press Submit at 22:00 MYT |
| Video narration | An AI clone of the owner's English voice (ElevenLabs), labelled on the last card of the video |

## Rules the AI worked under

- All code was written new in this repository during the build window. Libraries are declared dependencies in `pyproject.toml` and locked in `uv.lock`.
- The correct mode never reads ground truth or labels. A test feeds it mixed input and checks the output does not change.
- The disturbance scenario is fixed in `config/scenario.json` and was not tuned to make a target pass. Missed targets are reported as missed.
- Every public result number comes from `docs/MEASURED.md`, which prints the command that produced it; the Try it page's numbers come from `docs/TRY-SWEEP.md` and the CPU cost from `docs/THROUGHPUT.md`, each with its command. Anyone can run those commands again.
- Secrets (Kafka credentials, the dashboard ingest token) are runtime environment only and were never committed.

## How to check

- `docs/BUILD-LOG.md` has one line per work slice with its time, and the git history shows small commits through the build window.
- `docs/decisions/` records each design decision the plan left open.
- `uv run --frozen python tools/measure.py --jobs 3` reproduces the offline numbers.
