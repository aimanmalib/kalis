# 0023. Repository About box is filled by the owner, from the submission page

Date: 2026-11-28 · Status: accepted · Slice: PJ9 (part)

## Context

The pre-submission review asked for a repository description, at least three topics and the live board as the homepage.
The build agent may not change repository settings (`gh repo edit` is the owner's), and the repository is still private.

## Decision

- The About values live in `config/hantar.json` `repo_about`: the description is the one `gilap meta` proposes, the website
  is the live board, and eight topics follow GitHub's rules (lowercase letters, digits, hyphens; at most 20).
- `tools/hantar_page.py` renders them as copy rows in the "make the repository public" step of the owner's submission page,
  one row per topic because GitHub's topic field takes one at a time. That step's time estimate goes from 5 to 7 minutes.
- `tests/test_hantar_page.py` checks the values against GitHub's limits and that every one reaches the page.

## Consequences

Changing the description or topics is a config edit and a page re-render; nothing is set on GitHub until the owner saves
the About box. To undo: drop `repo_about` and the `$rows_about` line from `tools/hantar-page.html`.
