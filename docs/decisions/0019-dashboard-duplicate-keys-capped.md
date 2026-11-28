# ADR 0019: The dashboard's duplicate keys are capped

Status: accepted, 29 Nov 2026 02:45 MYT (PJ3 fix). Follows ADR 0018.

## Context

Since ADR 0018 the live run never ends. The dashboard (`MODE=web`) counted leaked duplicates with one Python set of record
keys per pipeline, and nothing ever left the set: 20 trucks at 1 Hz on two streams add about 40 keys a second. The review
measured the container's RSS rising 6.4 MB in 240 s, about 2 GB a day against a 768 MiB limit, so the container would have
been killed and restarted about every 8 hours during judging.

## Decision

1. `dup_keys` is an `OrderedDict` per pipeline used as an LRU of `dup_keys_max` keys (`config/web.json`, 30000). A key seen
   again counts one leaked duplicate and moves to the newest end; past the cap the oldest key is dropped.
2. 30000 keys is 25 minutes of the live run. A duplicate reaches the dashboard at most the longest outage plus the release
   delay plus the duplicate delay after its original (480 + 30 + 20 s in `config/scenario.json`, 10600 keys); a test keeps the
   cap above that bound when the scenario changes.
3. `tools/soak.py` feeds the dashboard state what the relays would post and reports its size as `state_bytes.web`. Its
   windows run at `web_window_max_envelopes` (`config/soak.json`, 300) so they are full inside the first half; the duplicate
   cap is the live value. The same peak-growth check applies.

## Consequences

The dashboard's memory is bounded by its configured caps. A duplicate arriving more than 25 minutes after its original is
not counted on the live page; the offline measurer (`docs/MEASURED.md`) still counts every duplicate.
