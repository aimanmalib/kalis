# 0026: The submission page follows the real form, one Condense version, a jury ZIP

Date: 2026-11-29 · Status: accepted

## Context

The submission page (ADR 0015) was written before the organizers published the form. It assumed a Google Form with a
"Team ID" field, kept two versions of the Condense text (five blocks, or three transforms) and left a slot for the Condense
version. On 29 Nov 2026 the form was read without filling it: a Microsoft Form in five pages, no Team ID, a one-line
description limited to 150 characters, a Key Focus Area choice, one field for challenges, limitations and next steps, and a
required link to a ZIP with the architecture diagram and a Condense pipeline image. The same morning all five blocks went
live in Condense (ADR 0025).

## Decision

- `config/hantar.json` lists the form's fields in its order, with the page number in each label. A field may carry `max`;
  the page marks a value over it in red, and a test holds the real text to it.
- `mdh:<section>` puts the section name above its text, so the single "Challenges, limitations and next steps" field keeps
  three readable parts.
- `docs/hantar/HANTAR.md` keeps only the five-block text and names Condense v3.0.0. The AI disclosure says what README and
  `AI_USAGE.md` say: a Claude Code session installed the pipeline on the owner's instruction. The owner's declaration line
  on the page says the same instead of "you pressed Publish and Deploy".
- `tools/hantar_page.py` also writes the jury ZIP beside the page from committed files (`docs/architecture.svg`,
  `docs/screens/condense-pipeline.png`, the pipeline list with six Running and nothing secret on screen), with fixed
  timestamps so the same files give the same bytes. The owner uploads it to Drive; that link is theirs to make.

## Rollback

`git revert` this commit; the earlier page and text come back unchanged.
