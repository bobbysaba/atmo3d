"""The state behind the routes: the runs open here, one Snapshot a page, and how requests queue."""

import asyncio
import threading
import uuid
from collections import Counter, deque
from contextlib import nullcontext, suppress
from dataclasses import dataclass, field
from functools import wraps

import numpy as np
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from . import levels as surfaces, soundings, streams as flow3d, tools
from .. import public
from ..core import capabilities, timing as tm, track, vectors
from ..core.run import Cancelled, VolumeCache, check_cancelled, file_key, reporting
from ..core.services import pdecomp
from ..registry import Registry
from .maps import WIRE_VERSION
from .user_fields import field_list


@dataclass
class Snapshot:
    """A run as one page (browser tab) has it open: info["source"] names it in requests.
    Pages of the same run share its readers and caches, not what they compare it with."""
    run: object
    fields: object
    info: dict
    versions: dict
    sample: object
    meshes: deque
    series: dict = field(default_factory=dict)  # (regional.Series.compute's)
    reference: object = None  # (the Snapshot compared with)
    pair_alignment: tuple | None = None  # (id, storm offsets) of this run and the reference
    collection: tuple | None = None  # (id, further members)
    alignment: tuple | None = None  # (id, storm offsets) of the ensemble
    panels: dict = field(default_factory=dict)  # folder: Snapshot of up to three linked maps


def first_echo(run, F, name):
    """The first output with a storm in it (reflectivity of 20 dBZ near 1 km), found by halving
    from outputs 0 and the last: 0 when the first has one (one plane read) or none does."""
    if name is None:
        return 0
    k = int(np.argmin(np.abs(np.asarray(run.z) - 1))) if run.grid else 0

    def echo(t):
        try:
            a = F.plane(name, t, *surfaces.split(run, k))
        except (LookupError, OSError, ValueError, RuntimeError):
            return False
        return bool(np.any(a >= 20))

    low, high = 0, len(run.times) - 1
    if echo(low) or not echo(high):
        return 0
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if echo(middle) else (middle, high)
    return high


def require_local(request, view=False):
    """Refuse a request that is not from a private local browser session. view: it only
    looks (a time series, a comparison), which a public demo allows; anything else is
    refused there."""
    if public.ACTIVE:
        if view:
            return
        raise HTTPException(403, public.WHY)
    if (not request.client or request.client.host not in ("127.0.0.1", "::1")
            or request.url.hostname not in ("127.0.0.1", "::1", "localhost")
            or request.headers.get("sec-fetch-site") != "same-origin"):
        raise HTTPException(403, "This action requires a private local browser session")


def compatible(a, b):
    return (a.grid and b.grid and a.model == b.model and all(
        np.array_equal(getattr(a, key, None), getattr(b, key, None))
        for key in ("xh", "yh", "xf", "yf", "z")))


def place_issue(a, b):
    """Why b cannot be drawn on a's map to be subtracted ("": it can): the same x, y must be
    the same place, and a field's name the same quantity."""
    if a is b:
        return ""
    if a.model != b.model or a.grid != b.grid:
        return "Comparison needs two runs of the same model"
    if not a.grid and (a.geo is None or b.geo is None):
        return "Comparison needs runs whose location is known"
    ga, gb = getattr(a, "geo", None), getattr(b, "geo", None)
    if ga is None and gb is None or ga is not None and gb is not None and ga.crs == gb.crs \
            and np.allclose((ga.x0, ga.y0), (gb.x0, gb.y0), rtol=0, atol=1e-6):
        return ""
    return "Comparison needs the same map projection and origin"


def match_outputs(members, t, events):
    from ..figures.spec import tindex

    target = float(members[0].run.times[t])
    if events is not None:
        if len(events) != len(members) or any(
                not 0 <= i < len(m.run.times) for i, m in zip(events, members)):
            raise HTTPException(422, "Choose one event output per run")
        target -= float(members[0].run.times[events[0]])
    indices = [t]
    for j, member in enumerate(members[1:], 1):
        origin = float(member.run.times[events[j]]) if events is not None else 0.
        indices.append(tindex(member.run, target + origin))
    return indices


def scheduled(gate=None):
    def decorate(fn):
        @wraps(fn)
        async def endpoint(**kwargs):
            request = kwargs["request"]
            stopped = threading.Event()
            request.state.cancelled = stopped.is_set
            queued = None

            async def watch():
                # FastAPI has already parsed the body. Only this task reads disconnects.
                while (await request.receive())["type"] != "http.disconnect":
                    pass
                stopped.set()
                if queued is not None:
                    queued.cancel()

            def run():
                with reporting(cancelled=stopped.is_set):
                    check_cancelled()
                    result = fn(**kwargs)
                    check_cancelled()
                    return result

            async def dispatch():
                nonlocal queued
                async with gate or nullcontext():
                    # Once admitted, keep the slot until the worker actually stops.
                    queued = None
                    if stopped.is_set():
                        raise Cancelled()
                    return await run_in_threadpool(run)

            watcher = asyncio.create_task(watch())
            try:
                if gate is None or not gate.locked():
                    return await dispatch()
                queued = asyncio.create_task(dispatch())
                try:
                    return await queued
                except asyncio.CancelledError:
                    if not stopped.is_set() or asyncio.current_task().cancelling():
                        raise
                    raise Cancelled() from None
            except Cancelled as e:
                raise HTTPException(499, "request cancelled") from e
            finally:
                stopped.set()
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
        return endpoint
    return decorate


IDLE = "This page was idle and was closed to make room for other visitors. Reload to continue."
PAGES = 16  # (an open page keeps its place: its update check asks at least each interval)


class Service:
    """What every request shares: the open pages, their readers' cache budget, and the locks."""

    def __init__(self, path, cache_gb, workers, timing):
        self.cache_gb, self.workers, self.timing = cache_gb, workers, timing
        # Every run opened here (the main one, linked maps, ensemble members) shares one budget.
        self.volumes = VolumeCache(cache_gb)
        # The pages' snapshots by source, least recently used first; current: the newest page's,
        # for requests that name none (Figures, the performance view).
        self.pages, self.pages_lock = {}, threading.Lock()
        self.current = None
        self.refresh_lock = threading.Lock()
        self.busy = 0  # API requests being served or waiting for a worker (the performance view)
        self.streams = {}  # {session: queue of progress messages} of the open event sockets
        self.watching = Counter()  # (public demo: the event sockets open for each page)
        # Queue bulk jobs before they consume worker threads. Interactive requests bypass both queues.
        self.bulk = asyncio.Semaphore(1)
        self.speculative = asyncio.Semaphore(1)
        if path:
            self.add_page(self.open_run(path))
        self.first = self.current  # (a public demo opens every new visitor here)
        self.catalog = {self.current.run.path} if self.current else set()
        self.found = set()  # (runs in the folders typed in the dataset library: a rescan keeps them)

    def open_run(self, folder):
        from .. import config as settings
        # Keys of its own isolate replacement files from reads still finishing on the old run.
        run, F = Registry(folder, self.cache_gb, self.workers, cache=self.volumes.scoped()).get()
        if not run.grid and not run.can("native_polar"):
            raise ValueError("The map service requires grid levels or native sweeps")
        tm.time_reads(run)
        source = uuid.uuid4().hex
        fields, user_off = field_list(F, tracked=True)
        if not fields:
            raise ValueError("No visible map fields in this run")
        visible = {f["name"] for f in fields}
        default_fill = next((n for n in (F.role("refl"), F.role("cref")) if n in visible),
                            fields[0]["name"])
        default_contour = F.role("w")
        if default_contour not in visible or F[default_contour].ndim != 3:
            default_contour = ""

        available = {key: capabilities.can(run, key) for key in capabilities.CAPS
                     if capabilities.offers(run, key)}
        wind_frames = [f for f in vectors.frames(run).values() if f != "storm"] if (
            run.grid and "wind" in vectors.options(F).values()) else []
        if run.grid:
            axes = dict(extent=list(map(float, (run.xh[0], run.xh[-1], run.yh[0], run.yh[-1]))),
                        ni=run.ni, nj=run.nj, nk=run.nk, xh=list(map(float, run.xh)),
                        yh=list(map(float, run.yh)), z=list(map(float, run.z)))
        else:
            axes = dict(nk=run.nsweeps, extent=list(map(float, run.extent)))
        uniform = flow3d.uniform(run)
        placed = bool(run.grid and min(run.ni, run.nj, run.nk) >= 2)  # (stretched grids too)
        volumes = placed or bool(not run.grid and run.sampled)  # (a radar samples its sweeps)
        info = dict(version=WIRE_VERSION, source=source, name=run.name, path=run.path,
                    uniform_grid=uniform, scene_layers=volumes, streamlines=bool(placed and wind_frames and
                        all(n and n in F for n in run.catalog.names(("u", "v", "w")))),
                    track_metrics=track.metrics(run)
                        if available.get("tracking") and (placed or not run.grid) else None,
                    native_parcels=bool(available.get("parcels") and not getattr(run, "traced_parcels", False)),
                    storm_winds=bool(placed and available.get("tracking") and wind_frames
                                     and "storm" in vectors.frames(run).values()),
                    model=run.model, wind_frames=wind_frames,
                    # (a regridded radar run says so on its maps; native sweeps are what they show)
                    view_note=run.view_note() if run.grid else "",
                    vectors=[dict(key=k, label=label, units=vectors.VECTORS[k].units)
                             for label, k in vectors.options(F).items()] if wind_frames else [],
                    terrain=bool(run.grid and run.terrain), base_state=soundings.has_base(run), **axes, capabilities=available,
                    times=[float(x) for x in run.times],
                    time_labels=[run.time_label(i) for i in range(len(run.times))],
                    fields=fields, fill=default_fill, refl=F.role("refl") or F.role("cref"), contour=default_contour, timing=bool(self.timing),
                    public=public.ACTIVE, tools=[] if public.ACTIVE else tools.offered(run), maxpix=max(100, int(settings.get("maxpix") or 900)), user_off=user_off)

        if public.ACTIVE:  # (whole-run jobs: off, the tool says why)
            info["native_parcels"] = False
            if "pdecomp" in available:
                available["pdecomp"] = False
                info["pressure_error"] = public.WHY
        elif available.get("pdecomp") is False:
            info["pressure_error"] = pdecomp.unavailable_reason(run)
        versions = {f: file_key(f) for f in dict.fromkeys(run.files)}
        return Snapshot(run, F, info, versions, soundings.sampler(run), deque(maxlen=2))

    def add_page(self, snapshot):
        with self.pages_lock:
            self.pages[snapshot.info["source"]] = self.current = snapshot
            while len(self.pages) > PAGES:
                del self.pages[next(iter(self.pages))]
        return snapshot

    def page(self, source, detail="This page's run is no longer open here. Reload the page."):
        if public.ACTIVE and (public.idle(source) or not public.counted(source)):
            public.close_session(source)
            self.drop(source)
            raise HTTPException(409, IDLE)
        with self.pages_lock:
            snapshot = self.pages.pop(source, None)
            if snapshot is not None:
                self.pages[source] = snapshot
                return snapshot
        raise HTTPException(409, detail)

    def drop(self, source):
        with self.pages_lock:
            self.pages.pop(source, None)

    def is_open(self, snapshot):
        return self.pages.get(snapshot.info["source"]) is snapshot

    def panel_run(self, request, primary, folder):
        require_local(request, view=True)
        with self.refresh_lock:
            panel_runs = primary.panels
            if not self.is_open(primary) or folder not in self.catalog:
                raise HTTPException(409, "Refresh the dataset list and select the linked run again")
            if folder == primary.run.path:
                return primary
            member = panel_runs.pop(folder, None)
            if member is None:
                try:
                    member = self.open_run(folder)
                except Exception as e:
                    raise HTTPException(503, "Could not open the linked dataset") from e
                if not compatible(primary.run, member.run):
                    raise HTTPException(422, "Linked maps require matching models, grids and levels")
                if len(panel_runs) >= 3:
                    del panel_runs[next(iter(panel_runs))]
            panel_runs[folder] = member
            return member

    def check_files(self, snapshot, t):
        run = snapshot.run
        if not 0 <= t < len(run.times):
            raise HTTPException(404, f"no output {t}")
        # Some readers also use the first output as a base state.
        try:
            for f in {run.files[0], run.files[t]}:
                if snapshot.versions[f] != file_key(f):
                    raise HTTPException(409, "Output changed. Refresh the run.")
        except OSError as e:
            raise HTTPException(409, "Output unavailable. Refresh the run.") from e

    def check_output(self, snapshot, t):
        self.check_files(snapshot, t)
        if not self.is_open(snapshot):
            raise HTTPException(409, "Run refreshed. Reload this page.")

    def regional_run(self, request, query):
        require_local(request, view=True)
        return self.page(query.source, "Run changed. Reload the page.")
