# 0015. Submission text and the owner's submission page

Status: accepted, 2026-11-28

## Context

The rules (V1.1, section 10) ask for a Google Form with a fixed list of fields: team, title, short description, target user,
problem, solution, how Condense is used, judge access to the pipeline, architecture diagram, video, public repository with the
full commit id, write-up sections (challenges, limitations, next steps), declarations and an optional live link. The first
`docs/hantar/HANTAR.md` followed an earlier outline and carried two claims that were not true (a map library the dashboard does
not use, and TLS on a cluster that uses SASL without TLS). The owner submits by hand from a file drop that opens pages in a sandbox.

## Decision

- `docs/hantar/HANTAR.md` keeps the PRD's headings (Tagline, Summary, Description, How we used Condense, Built with, AI
  disclosure, Links) and adds one `## ` section for each other form field; a form field may join two sections. "How I used Condense" holds two versions under `### `: all five
  blocks in Condense, or only the three transforms. The owner picks the one that matches the workspace on the day; there is no
  version for zero blocks, because the rules screen out entries whose pipeline does not run on Condense.
- Slots that wait for a fact (Condense version, YouTube link) stay as `<<TBD name>>`. The commit id is not a slot in the text:
  writing it into the file would change it.
- `tools/hantar_page.py` renders `~/portal/uploads/kalis-HANTAR.html` from that text, with the field order and literal values in
  `config/hantar.json`. The page prints the full commit id at render time, lists every open slot at the top and marks the fields
  that hold one. Re-render after the last commit.
- The install page and the submission page share `tools/owner-page.css` and `tools/owner-page.js` (copy with
  `document.execCommand`, no storage APIs).

## Consequences

The form text has one source. A renamed heading in `HANTAR.md` fails a test instead of dropping a form field. The page does not
know the real form's field names until the owner sends screenshots of it; labels say what each value is for.

Undo: delete the page from the file drop; the text file stays usable on its own.
