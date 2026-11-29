# 0027: Deck architecture slide redrawn once after the Condense install

Date: 2026-11-29 · Status: accepted

## Context
The deck (10 slides) was built before the Condense install. Its architecture slide showed generic role names on
"Condense Kafka" topics, with the relay and dashboard outside. After the install (ADR 0025) all five blocks run in the
Condense workspace and only the dashboard runs on our host. The pre-submission plan says to stop polishing the deck and
redraw this one slide once so it matches the real blocks.

## Decision
- `tools/deck_img.py` draws the slide with the block names used in the workspace (`kalis-gen`, `kalis-inject`,
  `kalis-correct`, `kalis-naive`, `kalis-relay`). The dashed frame is the workspace and wraps the relay. The dashboard
  sits outside it, labelled "on our host, over HTTPS". This matches `docs/architecture.svg`.
- Slide 5 bullets name the block types (Input Connector, Transforms, Output Connector) and say who builds the image.
  No numbers are added.
- The deck is regenerated with the house deck engine and copied to the owner's file drop. No other slide changes.

## Rollback
`git revert` this commit, then regenerate the deck and copy it to the file drop again.
