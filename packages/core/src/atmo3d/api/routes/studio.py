"""The Figures tab: the one open figure document, its preview and its files."""

import asyncio
from contextlib import contextmanager
from typing import Literal
from urllib.parse import quote

from fastapi import HTTPException, Query, Request
from fastapi.responses import Response

from .. import parcels
from ...registry import Registry
from ..exporting import Save
from ..sending import Sending
from ..service import require_local, scheduled
from ..edits import Change, Opening
from ..studio import Stale, Studio
from ..transfer import MapTransfer


def register(app, svc):
    page, check_output = svc.page, svc.check_output

    @app.post("/api/figure")
    def figure(request: Request, frame: MapTransfer):
        if frame.comparison or frame.ensemble:
            require_local(request)
        snapshot = page(frame.source, "Run changed. Reload the map before saving.")
        check_output(snapshot, frame.t)
        try:
            pf = parcels.native(snapshot) if frame.parcels else None
            doc = frame.document(snapshot.run, snapshot.fields, pf,
                                 reference=snapshot.reference, collection=snapshot.collection)
            check_output(snapshot, frame.t)
            return doc
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e

    studio = Studio(lambda: Registry(None, svc.cache_gb, svc.workers, cache=svc.volumes.scoped()))
    drawing = asyncio.Semaphore(1)  # (one figure is drawn at a time)

    @contextmanager
    def figure_studio(request=None):
        """The one open figure, reading the open run through Explore's cache.  request: of a
        change to it or of files, which only a private local session may ask for."""
        if request is not None:
            require_local(request)
        studio.use(svc.current.run, svc.current.fields)
        try:
            yield studio
        except Stale as e:
            raise HTTPException(409, str(e)) from e
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e

    def scene_of(s, now):
        """What makes the scene3d settings of Explore's 3D view; None when it shows another run."""
        snapshot = now and svc.pages.get(now.source)
        if snapshot is None or snapshot.run is not s.data.run:
            return None

        def make():
            pf = parcels.native(snapshot) if now.view.parcels else None
            return now.view.document(snapshot.run, snapshot.fields, pf)["kinds"]["scene"]["scene3d"]
        return make

    @app.get("/api/studio/doc")
    def studio_doc():
        with figure_studio() as s:
            return s.state()

    @app.get("/api/studio/saved")
    def studio_saved(request: Request):
        with figure_studio(request) as s:
            return s.saved()

    @app.get("/api/studio/file")
    def studio_file(request: Request):
        with figure_studio(request) as s:
            return Response(s.file(), media_type="application/json",
                            headers={"Content-Disposition": 'attachment; filename="figure.json"'})

    @app.post("/api/studio/open")
    def studio_open(request: Request, what: Opening):
        with figure_studio(request) as s:
            return s.open(what, scene_of(s, what.scene))

    @app.post("/api/studio/send")
    def studio_send(request: Request, sent: Sending):
        with figure_studio(request) as s:
            snapshot, view = page(sent.source, "Run changed. Reload Explore before sending."), sent.view
            if view.kind == "map" and view.source != sent.source:
                raise HTTPException(409, "Run changed. Reload Explore before sending.")
            check_output(snapshot, view.t)
            pf = parcels.native(snapshot) if getattr(view, "parcels", None) else None
            doc = view.document(snapshot.run, snapshot.fields, pf, reference=snapshot.reference, collection=snapshot.collection)
            check_output(snapshot, view.t)
            return s.receive(doc, sent, view.needs(snapshot.fields))

    @app.post("/api/studio/edit")
    def studio_edit(request: Request, change: Change):
        with figure_studio(request) as s:
            return s.change(change, scene_of(s, change.scene))

    @app.get("/api/studio/inspect")
    def studio_inspect(rev: int, node: str = "figure", tool: str = "", part: str = "", row: str = ""):
        with figure_studio() as s:
            return s.inspect(rev, node=node, tool=tool, part=part, row=row)

    @app.get("/api/studio/values")
    def studio_values(rev: int, panel: int, layer: int, run: int | None = None):
        with figure_studio() as s:
            return s.values(rev, panel, layer, run)

    @app.get("/api/studio/find")
    def studio_find(rev: int, q: str = Query(max_length=100), node: str = "figure"):
        with figure_studio() as s:
            return s.find(rev, q, node)

    @app.post("/api/studio/step")
    def studio_step(request: Request, rev: int, way: Literal["undo", "redo"]):
        with figure_studio(request) as s:
            return s.step(rev, way)

    @app.get("/api/studio/preview")
    @scheduled(drawing)
    def studio_preview(request: Request, rev: int, frame: int | None = None, draft: bool = False):
        with figure_studio() as s:
            return Response(s.preview(rev, frame, draft, request.state.cancelled),
                            media_type="application/octet-stream")

    @app.get("/api/studio/export")
    def studio_export(request: Request, rev: int):
        with figure_studio(request) as s:
            return s.exporter.options(rev)

    @app.get("/api/studio/runs")
    def studio_runs(request: Request):
        with figure_studio(request) as s:
            return s.exporter.runs()

    @app.post("/api/studio/save")
    def studio_save(request: Request, ask: Save):
        with figure_studio(request) as s:
            return s.exporter.start(ask)

    @app.get("/api/studio/job")
    def studio_job(request: Request):
        with figure_studio(request) as s:
            return s.exporter.job

    @app.post("/api/studio/stop")
    def studio_stop(request: Request):
        with figure_studio(request) as s:
            return s.exporter.stop()

    @app.get("/api/studio/image")
    @scheduled(drawing)
    def studio_image(request: Request, rev: int):
        with figure_studio(request) as s:
            image, media, name = s.exporter.image(rev, request.state.cancelled)
            return Response(image, media_type=media, headers={"X-File-Name": quote(name)})

    @app.get("/api/studio/check")
    @scheduled(drawing)
    def studio_check(request: Request, rev: int, minimum: float = Query(7, ge=0, le=100)):
        with figure_studio(request) as s:
            return s.exporter.check(rev, minimum, request.state.cancelled)
