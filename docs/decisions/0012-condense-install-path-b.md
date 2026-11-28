# ADR 0012: Condense install page for Path B (custom transforms from GitLab)

Status: accepted, 28 Nov 2026 21:10 MYT (build window hour 21). Replaces the page content of ADR 0008; its rendering rules stay.

## Context

The first install page (ADR 0008) assumed a Split Utility, three HTTPS output connectors and GitHub. The workspace offers none of
these: the transform palette has only "Create a Custom Transform", the connector palette has no HTTP output, and the owner chose
a separate GitLab account for Condense (note `configure git gitlab.com/kalis-cfg-uhyr`). Topics are already created with two
partitions (the sandbox role cannot pick one), and the old page carried the ingest token inside output URLs.

## Decision

1. Condense runs the three transforms (`inject`, `correct`, `naive`) as one published Application from the GitLab repo, each box
   with explicit input and output topics, the Kafka ENVs and `KALIS_OFFSET_RESET=latest` (no replay of earlier runs).
2. The fleet generator and the relay to the dashboard stay on the host: `deploy/live.sh fleet` starts only those two. They stand
   for the vehicles and the customer system outside Condense, and keep the ingest token off the page and out of Condense.
3. Host transforms are stopped (`deploy/live.sh stop`) before the Condense boxes are deployed, so no record is processed twice.
   The fleet starts after the boxes are green.
4. The page holds no secret: Kafka password pasted from the team thread; no token. Labels, repo, commands and step minutes live in
   `config/condense.json`; the topic list is `kafka.create` plus the simulator's raw topic.
5. The unused `disturbed` and `truth` topic names are removed from `config/kalis.json`.

## Consequences

- If the relay can later run in Condense as a custom connector, that is a new MODE-free change: add a box and stop the host relay.
- The GitLab repo must hold the code before the session; the page tells the owner to stop with a note if the repo list is empty.
- Rollback: `git revert` and re-render; the host live run (`deploy/live.sh start`) keeps working without Condense.
