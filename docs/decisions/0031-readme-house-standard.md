# 0031. README and repository front page to the house standard; release v1.0.1

Status: accepted, 2026-11-29.

## Context

The owner reviewed the repository front page before submitting and found it below the standard of his other public
repositories. The README check reported three gaps: no "Work with Sasa Teguh" card, community files that GitHub and the
check look for at the root (`CHANGELOG.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`) kept under `docs/` and `.github/`, and
an empty repository description. Judges also had no single place that maps the event's requirements and the five judging
criteria to evidence, and the strongest proof that the pipeline runs on Condense (the workspace's pipeline list and a
block's logs) was in the video and the jury ZIP but not on the front page.

## Decision

- The README gains "Who it is for", "Configure 2026 requirements", "Judging criteria, and where to look", the live run
  measured from the blocks in the Condense workspace (a copy of the last section of `docs/MEASURED.md`), the two Condense
  screenshots, "Notes for the Condense team" and the house card. The targets Kalis misses move from the results table
  into Limitations, with the same numbers. Every number in the results section is still checked against
  `docs/MEASURED.md` by `tests/test_hantar_numbers.py`.
- `CHANGELOG.md`, `CODE_OF_CONDUCT.md` and `SECURITY.md` move to the repository root (`git mv`); links follow.
- The submission text (`docs/hantar/HANTAR.md`) adds the live numbers measured from the five blocks to "How we used
  Condense" and gives judges a second way to ask for workspace access (an e-mail address next to the team thread).
- The jury ZIP adds a PNG of the architecture diagram (rendered from `docs/architecture.svg` with `cairosvg`, 2400 px
  wide) and the Logs tab of the `kalis-correct` block, next to the SVG and the pipeline list it already held.
- The repository About box (description, website, eight topics) is set with `gh repo edit` from the values in
  `config/hantar.json` `repo_about`, during the owner's interactive session, instead of by hand as ADR 0023 planned.
- The next commit after this slice is tagged `v1.0.1` (ADR 0030: tags never move) and the owner's submission page and jury
  ZIP are rendered again from it. No code, configuration or measurement changes in this slice.

- Once the demo video is on YouTube (unlisted, the house channel), its link replaces the in-repository file as the video
  link in the README and the submission text, in a follow-up commit tagged `v1.0.2`; `video/demo.mp4` stays.
- Later the same day the house card came out again: the event's code of conduct (rules V1.1 §14) says "This applies on
  Discord, on calls, in repositories and in private messages. No spam or selling." A "Book a call" link in the entry
  repository is not worth that risk during judging. The README check records the exception for this entry
  (`readme_kecuali = ["upah"]` in the house tooling, with the quoted rule).

## Undo

`git revert` of this slice; `gh release delete v1.0.2 --cleanup-tag` and `v1.0.1`; clear the About box in the repository settings.
