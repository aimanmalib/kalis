"""Create the Kalis topics once through the Condense Kafka sandbox console (the Kafka user itself cannot create topics).

    uv run --frozen python tools/kafka_topics.py --env-file ~/.config/kalis/kafka.env          # list only
    uv run --frozen python tools/kafka_topics.py --env-file ~/.config/kalis/kafka.env --create # create what is missing

Topic names: team prefix + `config/kalis.json` `kafka.create`; partitions and replication from `kafka.create_spec`.
The console login is read from the env file and never printed. The sandbox asks teams for under ten topics, so the tool
refuses to go past `--max` topics with the prefix. Sign in, list, create, sign out: nothing else is called.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalis import config  # noqa: E402


def read_env(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class Console:
    def __init__(self, base: str):
        self.base = base.rstrip("/") + "/api/v1"
        self.http = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.http.open(req, timeout=30) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw.strip() else None
        except urllib.error.HTTPError as err:
            raw = err.read()
            try:
                return err.code, json.loads(raw)
            except ValueError:
                return err.code, raw[:200].decode("utf-8", "replace")


def topic_names(listing: object) -> list[str]:
    items = listing.get("topics", listing.get("data", [])) if isinstance(listing, dict) else listing or []
    return sorted(t if isinstance(t, str) else t.get("name", "") for t in items)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env-file", type=Path, required=True)
    ap.add_argument("--create", action="store_true")
    ap.add_argument("--max", type=int, default=10)
    args = ap.parse_args()
    env = read_env(args.env_file.expanduser())
    cfg = config.settings()["kafka"]
    pre = env.get("KAFKA_TOPIC_PREFIX") or cfg["team_prefix"]
    want = [f"{pre}{cfg['topics'][s]}" for s in cfg["create"]]
    con = Console(env["KAFKA_CONSOLE_URL"])
    cluster = env["KAFKA_CONSOLE_CLUSTER_ID"]
    code, _ = con.call("POST", "/auth/signin", {"username": env["KAFKA_SASL_USERNAME"], "password": env["KAFKA_CONSOLE_PASSWORD"]})
    if code >= 300:
        print(f"sign in refused: HTTP {code}", file=sys.stderr)
        return 1
    try:
        code, listing = con.call("GET", f"/clusters/{cluster}/topics")
        have = [t for t in topic_names(listing) if t.startswith(pre)]
        print(json.dumps({"list_http": code, "team_topics": have}))
        missing = [t for t in want if t not in have]
        if not args.create or not missing:
            print(json.dumps({"missing": missing}))
            return 0
        if len(have) + len(missing) > args.max:
            print(f"refused: {len(have)} + {len(missing)} would pass the limit of {args.max}", file=sys.stderr)
            return 1
        for name in missing:
            code, body = con.call("POST", f"/clusters/{cluster}/topics", {"name": name, **cfg["create_spec"]})
            print(json.dumps({"create": name, "http": code, "reply": body}))
            if code >= 300:
                return 1
        return 0
    finally:
        con.call("POST", "/auth/signout")


if __name__ == "__main__":
    sys.exit(main())
