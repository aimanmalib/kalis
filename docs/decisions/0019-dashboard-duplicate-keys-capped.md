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
4. `tools/web_capacity.py` fills every dashboard window to its live cap from a real snapshot and reports the process memory,
   because the live windows take days to fill and a 30-minute RSS sample cannot show their ceiling.

## Measured (28 Nov 2026)

- Soak, 8 simulated hours at x67.9: dashboard state 22.76 to 22.86 MB every hour; `failed` empty (`docs/soak.json`).
- Live container after the deploy: RSS 64.6 MB at start, rising while the LRU filled (25 minutes), then 95 to 106 MB over the
  next 15 minutes as the capped windows keep filling (labels 160 a minute, alerts about 15 a minute).
- `tools/web_capacity.py` on the live snapshot, all windows at 60000 and both LRUs at 30000: RSS 431 MB after filling, peak
  563 MB while scoring and saving, 441 MB after a second full window (no growth past the caps). The container limit is 768 MiB;
  the server itself adds about 40 MB. At the live rates the alert windows reach their cap after about three days.

## Consequences

The dashboard's memory is bounded by its configured caps. A duplicate arriving more than 25 minutes after its original is
not counted on the live page; the offline measurer (`docs/MEASURED.md`) still counts every duplicate.
