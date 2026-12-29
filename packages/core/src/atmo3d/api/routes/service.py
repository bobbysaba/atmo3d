"""The service itself: settings, progress and update messages, resources, timing."""

import asyncio
import os
import queue
import threading
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, WebSocket, WebSocketDisconnect

from .. import app_settings, soundings
from ... import public
from ...core import timing as tm
from ...registry import count_files
from ..service import IDLE, require_local

GRACE = 5  # (seconds a public demo keeps a closed page's place: a reload or a dropped socket)


def origin_ok(ws):
    """A public demo's socket: from a page on this host, or one in ATMO3D_ORIGINS
    (host[:port], comma-separated: the proxy's public name)."""
    origin = ws.headers.get("origin")
    hosts = [h.strip() for h in os.environ.get("ATMO3D_ORIGINS", "").split(",") if h.strip()]
    return origin is None or urlsplit(origin).netloc in (hosts or [ws.headers.get("host")])


def register(app, svc):
    page, streams, workers, timing = svc.page, svc.streams, svc.workers, svc.timing
    watching = svc.watching

    def release(source):
        if not watching[source]:
            watching.pop(source, None)
            public.close_session(source)
            svc.drop(source)

    @app.get("/api/config")
    def settings_form(request: Request):
        """The atmo3d settings file as a form (config.KEYS): values, where each comes
        from, and any problem."""
        require_local(request)
        return app_settings.form()

    @app.post("/api/config")
    def save_settings(request: Request, body: app_settings.Values):
        require_local(request)
        try:
            return app_settings.save(body.values)
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e

    @app.websocket("/api/events/{session}")
    async def events(ws: WebSocket, session: str, interval: int = 60, source_id: str = ""):
        interval = max(5, interval)
        if public.ACTIVE and not origin_ok(ws):
            await ws.close(code=1008)
            return
        if session in streams:
            await ws.close()
            return
        updates = streams[session] = queue.Queue(maxsize=32)
        watching[source_id] += 1
        try:
            await ws.accept()
            check = time.monotonic() + interval
            while True:
                if public.ACTIVE and public.idle(source_id):
                    public.close_session(source_id)
                    svc.drop(source_id)
                    await ws.send_json(dict(idle=True, detail=IDLE))
                    await ws.close()
                    return
                while not updates.empty():
                    await ws.send_json(updates.get_nowait())
                if time.monotonic() >= check:
                    try:
                        info = page(source_id).info
                    except HTTPException:  # (none named, or a page left idle too long)
                        info = svc.current.info
                    found = await asyncio.to_thread(count_files, info["path"], info["model"])
                    await ws.send_json(dict(outputs=found, available=len(info["times"]), source=info["source"]))
                    check = time.monotonic() + interval
                try:
                    await asyncio.wait_for(ws.receive_text(), 0.1)
                except asyncio.TimeoutError:
                    pass
        except WebSocketDisconnect:
            pass
        finally:
            streams.pop(session, None)
            watching[source_id] -= 1
            if public.ACTIVE:
                asyncio.get_running_loop().call_later(GRACE, release, source_id)
            elif not watching[source_id]:
                del watching[source_id]

    log_lock = threading.Lock()

    @app.get("/api/ping")
    def ping(source_id: str = ""):
        """Also: the visitor did something on this page (a public demo closes idle pages)."""
        if public.ACTIVE and source_id:
            public.touch(source_id)
        return {}

    @app.get("/api/performance")
    def performance():
        """Measured resources only (cache, memory, readers): None where unknown."""
        from ... import config
        used, budget, n = svc.current.run.cache_info()
        return dict(cache_used_gb=used, cache_budget_gb=budget, cached_fields=n,
                    job_memory_gb=config.job_memory_used_gb(), cpus=config.job_cpus(),
                    workers=workers, timing=bool(timing), requests=svc.busy)

    @app.post("/api/cache/clear")
    def clear_cache(request: Request, source_id: str):
        require_local(request)
        snapshot = page(source_id, "The service reopened the run. Reload this page to continue.")
        snapshot.run.clear_cache()
        snapshot.meshes.clear()
        snapshot.series.clear()
        snapshot.sample = soundings.sampler(snapshot.run)
        return performance()

    @app.post("/api/timing")
    async def timing_record(req: Request):
        if not timing:
            return {}
        rec = await req.json()
        with log_lock:
            tm.write(timing, rec)
        return {}
