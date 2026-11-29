"""FastAPI app for MODE=web: ingest, live state, SSE, the four pages and the "Try it" page. ADR 0009, ADR 0036."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from kalis import config
from kalis.generator import load_routes
from kalis.web import map as schematic
from kalis.web import try_run
from kalis.web.ingest import (
    ClientAddress,
    IngestError,
    RateLimiter,
    check_envelope,
    load_token,
    parse_body,
    token_ok,
)
from kalis.web.pages import STATIC_DIR, pick_lang, render
from kalis.web.state import LiveState

STATE_DIR_ENV = "KALIS_STATE_DIR"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
HTML_HEADERS = {"Cache-Control": "no-cache, no-transform", "Content-Security-Policy": CSP,
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin"}


class Hub:
    """Fan-out of live updates to SSE listeners; a slow listener loses updates instead of holding memory."""

    def __init__(self, queue_max: int):
        self.queue_max, self.listeners = queue_max, set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=self.queue_max)
        self.listeners.add(q)
        return q

    def publish(self, items: list[dict[str, Any]]) -> None:
        for q in list(self.listeners):
            for item in items:
                try:
                    q.put_nowait(item)
                except asyncio.QueueFull:
                    break


def create_app(token: str | None = None, state_dir: Path | None = None) -> FastAPI:
    web, cfg = config.load_json("web.json"), config.settings()
    sites = config.load_json("geofences.geojson")
    state = LiveState(web, cfg, sites)
    plan = {**schematic.build(load_routes(), sites, web["map"]), "tz": web["time_zone"], "feed_visible": int(web["feed_visible"])}
    token = token if token is not None else load_token()
    state_dir = state_dir or (Path(os.environ[STATE_DIR_ENV]) if os.environ.get(STATE_DIR_ENV) else None)
    limiter = RateLimiter(web["ingest"]["rate_per_s"], web["ingest"]["burst"])
    clients = ClientAddress(web["cloudflare_ranges"])
    hub = Hub(int(web["sse_queue_max"]))

    async def housekeeping() -> None:
        seen, saved = -1, -1
        tick = 0
        while True:
            await asyncio.sleep(1)
            tick += 1
            if state.version != seen and tick % max(1, int(web["metrics_every_s"])) == 0:
                seen = state.version
                m = await asyncio.to_thread(state.metrics, True)
                if m:
                    hub.publish([{"t": "metrics", "m": m}])
            if state_dir and state.version != saved and tick % max(1, int(web["snapshot_every_s"])) == 0:
                saved = state.version
                await asyncio.to_thread(state.save, state_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if state_dir:
            await asyncio.to_thread(state.load, state_dir)
            await asyncio.to_thread(state.metrics, True)
        task = asyncio.create_task(housekeeping())
        yield
        task.cancel()
        if state_dir:
            await asyncio.to_thread(state.save, state_dir)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.live, app.state.hub = state, hub
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def page(name: str, request: Request, extra: dict[str, Any] | None = None, status: int = 200) -> HTMLResponse:
        lang = pick_lang(request.query_params.get("lang"), request.headers.get("accept-language"))
        return HTMLResponse(render(name, lang, extra), status_code=status, headers=HTML_HEADERS)

    @app.get("/", response_class=HTMLResponse)
    async def live(request: Request):
        return page("live", request)

    @app.get("/device/{dev}", response_class=HTMLResponse)
    async def device(dev: str, request: Request):
        known = dev in state.devices()
        return page("device", request, {"device": dev}, 200 if known else 404)

    @app.get("/health", response_class=HTMLResponse)
    async def health(request: Request):
        return page("health", request)

    @app.get("/about", response_class=HTMLResponse)
    async def about(request: Request):
        return page("about", request)

    @app.get("/try", response_class=HTMLResponse)
    async def try_page(request: Request):
        return page("try", request, {f"range.{k}": v for k, v in try_run.bounds().items()})

    @app.get("/api/try")
    async def api_try(outage_s: str = "", dups: str = "0", jump: str = "0", shuffle: str = "0"):
        if outage_s and not (outage_s.isascii() and outage_s.isdigit() and len(outage_s) <= 6):
            return JSONResponse({"error": "outage_s must be a whole number of seconds"}, status_code=422)
        try:
            secs = int(outage_s) if outage_s else try_run.bounds()["default"]
            data = await asyncio.to_thread(try_run.run, secs, *(_flag(v) for v in (dups, jump, shuffle)))
        except ValueError as err:  # try_run.TryError (out of range) or a bad flag
            return JSONResponse({"error": str(err)}, status_code=422)
        return JSONResponse(data, headers={"Cache-Control": "public, max-age=300"})

    @app.get("/api/map")
    async def api_map():
        return JSONResponse(plan, headers={"Cache-Control": "public, max-age=300"})

    @app.get("/api/state")
    async def api_state():
        return {**state.view(), "metrics": state.metrics()}

    @app.get("/api/device/{dev}")
    async def api_device(dev: str):
        data = state.device(dev)
        return JSONResponse(data) if data else JSONResponse({"error": "unknown device"}, status_code=404)

    @app.get("/api/health")
    async def api_health():
        return {"devices": state.health_table(), "counts": state.counts, "last_post": state.last_post}

    @app.get("/api/stream")
    async def api_stream(request: Request):
        q = hub.subscribe()
        beat = float(web["sse_heartbeat_s"])

        async def events():
            try:
                yield "retry: 3000\n\n"
                while not await request.is_disconnected():
                    try:
                        item = await asyncio.wait_for(q.get(), timeout=beat)
                    except TimeoutError:
                        yield ": beat\n\n"
                        continue
                    yield f"data: {json.dumps(item, separators=(',', ':'))}\n\n"
            finally:
                hub.listeners.discard(q)

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})

    @app.post("/ingest/{given}/{stream}")
    async def ingest(given: str, stream: str, request: Request):
        if not token_ok(token, given):
            return JSONResponse({"error": "unknown token"}, status_code=403)
        if stream not in web["streams"]:
            return JSONResponse({"error": "unknown stream"}, status_code=404)
        client = clients.resolve(request.client.host if request.client else None, request.headers.get("cf-connecting-ip"))
        if not limiter.allow(f"{given}|{client}"):
            return JSONResponse({"error": "too many posts"}, status_code=429, headers={"Retry-After": "1"})
        limit = int(web["ingest"]["body_max_bytes"])
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            return JSONResponse({"error": "body too large"}, status_code=413)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > limit:
                return JSONResponse({"error": "body too large"}, status_code=413)
        try:
            envs = [check_envelope(e, stream) for e in parse_body(bytes(body), web["ingest"]["max_envelopes_per_post"])]
        except IngestError as err:
            return JSONResponse({"error": err.reason}, status_code=err.status)
        except UnicodeDecodeError:
            return JSONResponse({"error": "body is not UTF-8"}, status_code=422)
        updates = state.add(stream, envs)
        hub.publish(updates)
        return {"accepted": len(envs), "stream": stream}

    @app.get("/robots.txt")
    async def robots():
        return Response("User-agent: *\nAllow: /\nDisallow: /ingest/\n", media_type="text/plain")

    return app


def _flag(value: str) -> bool:
    if value in ("1", "true", "on"):
        return True
    if value in ("0", "false", "off", ""):
        return False
    raise ValueError(f"not a flag: {value[:20]}")


def run_web() -> int:
    import uvicorn

    web = config.load_json("web.json")
    port = int(os.environ.get("PORT") or web["port"])
    uvicorn.run(create_app(), host="0.0.0.0", port=port, proxy_headers=False, access_log=False)
    return 0
