# 0024. The relay names itself in its HTTP User-Agent

Date: 2026-11-29 · Status: accepted · Slice: K5 (Condense install)

## Context

Inside the Condense workspace the relay posts to the public dashboard URL, which sits behind Cloudflare. Its first batches
all came back as HTTP 403 and none reached the dashboard. Measured from our host: a POST with the default agent
`Python-urllib/3.12` gets Cloudflare's `error code: 1010` (browser integrity check); the same POST with the agent
`kalis-relay/0.1.0 (+https://kalis.sasateguh.com)` passes Cloudflare and reaches the app. On our host the relay had always
posted to the dashboard container directly (`http://kalis-web:8000`), so the problem never showed there.

## Decision

- `kalis/relay.py` sends `User-Agent: kalis-relay/<version> (+<dashboard URL>)` on every post (`user_agent()`).
- `KALIS_RELAY_USER_AGENT` overrides it without a code change. It is not in `config/kalis.json`, because that file's hash is
  recorded in `docs/MEASURED.md` and a relay header does not change any measured number.
- `tests/test_relay.py` checks the header and the override; the test fails on the previous code.

## Consequences

The relay works through Cloudflare without changing the zone's settings. To undo: remove `user_agent()` and the header,
and point `KALIS_RELAY_URL` at an address that does not pass through Cloudflare.
