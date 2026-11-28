# ADR 0008: Owner's Condense install page is rendered from config

Status: accepted, 28 Nov 2026 17:15 MYT (build window hour 15). Page content replaced by ADR 0012 (Path B); rendering rules stay.

## Context

Path B (ADR 0001) needs the owner to create, build, publish and deploy the Application inside the Condense workspace. Only the
owner can log in there. The page must give every value with a copy button, work inside the owner's file drop (a sandbox with no
storage), say what to do when a screen looks different, and must not drift from the topic names the code uses.

What the Condense documentation says (read as data): Application names are 3 to 63 lowercase letters; a published version is
immutable; a deployed Custom Transform takes ENVs and input and output topics in the pipeline editor; drafts idle for 3 hours are
deleted (organiser announcement).

## Decision

1. `tools/condense_page.py` renders `tools/condense-page.html` (Malay, owner-only) into the file drop. Topic names come from
   `config/kalis.json` through the same `topics_for` the Kafka transport uses; Condense labels (app name, version, image tag,
   Split rule, outputs, step minutes) live in `config/condense.json`.
2. Each transform gets `MODE`, `KALIS_TOPIC_IN`, `KALIS_TOPIC_OUT` and the Kafka ENVs explicitly (broker address, protocol and user read at render time from the local env file named in `config/condense.json`, so they stay out of the public repo), so the image works whether or
   not Condense injects its own connection settings.
3. The Kafka password is never on the page: the owner pastes it from the team thread. The ingest token is created now
   (`~/.config/kalis/ingest.token`, 0600; the deploy slice reuses it) and appears only inside the three HTTPS output URLs.
4. Fallbacks named on the page: no HTTP output connector (the dashboard reads the topics directly), topics missing (create six in
   the Kafka console, one partition each), a different cluster, GitHub asking for all private repos (cancel, Path A).
5. Copy uses `document.execCommand('copy')` on a temporary textarea; ticks are in memory only.

## Consequences

- Changing a topic, version or URL is a config change followed by one re-render.
- The page says the dashboard may not be live yet; HTTPS outputs retry until the deploy slice lands.
