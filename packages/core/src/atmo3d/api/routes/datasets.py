"""Finding, opening, refreshing and comparing with datasets."""

import os
import uuid
from collections import deque
from contextlib import nullcontext
from dataclasses import replace

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse

from .. import tools, user_fields
from ... import config, public
from ...core import models
from ..service import first_echo, require_local
from ..user_fields import field_list

VISITOR = "atmo3d_visitor"  # (a public demo counts browsers, not tabs: public.open_session)


def register(app, svc):
    (open_run, add_page, page, panel_run, refresh_lock, pages) = (
        svc.open_run, svc.add_page, svc.page, svc.panel_run, svc.refresh_lock, svc.pages)

    @app.get("/api/datasets")
    def datasets():
        paths, complete = config.scan_runs()
        held = list(pages.values())
        svc.catalog = {*(m.run.path for m in held), *paths, *(p for p in svc.found if models.exists(p))}
        # Searchable metadata only for runs this service already holds open: no new reads.
        held += [m for p in held for m in ([p.reference] if p.reference else []) + (p.collection[1] if p.collection else [])]
        metadata = {m.run.path: " · ".join(str(x) for x in (
            m.info.get("model"), m.info.get("name"), f"{len(m.info.get('times', []))} outputs",
            f"{m.info.get('nk')} levels", *(m.info.get("time_labels") or [])[:1]) if x)
            for m in held if m.run.path in svc.catalog}
        return dict(paths=sorted(svc.catalog), complete=complete, metadata=metadata,
                    sources=[] if public.ACTIVE else tools.sources(),
                    types={path: models.kind(path) for path in svc.catalog})

    @app.post("/api/find")
    def find(request: Request, folder: str):
        """The runs in a typed folder, within config.scan_runs's limits; they join the list."""
        from ...registry import is_run
        require_local(request)
        folder = config.expand(folder.strip())
        if not models.exists(folder):
            raise HTTPException(404, f"No such folder: {folder}")
        paths, complete = [], True
        if os.path.isdir(folder) and config.searchable(folder):
            paths, complete = config.scan_runs([folder])
        if not paths and is_run(folder):
            paths, complete = [folder], True
        elif not paths and os.path.isdir(folder) and not config.searchable(folder):
            raise HTTPException(422, f"{folder} is shared by many users, so it is not searched. "
                                     "Type a folder of your own inside it.")
        svc.found.update(paths)
        svc.catalog.update(paths)
        return dict(folder=folder, paths=paths, complete=complete,
                    types={p: models.kind(p) for p in paths})

    @app.get("/api/details")
    def details(folder: str):
        if folder not in svc.catalog:
            raise HTTPException(404, "Select a discovered dataset")
        try:
            snapshot = next((p for p in list(pages.values()) if p.run.path == folder), None)
            return (snapshot or open_run(folder)).info
        except Exception as e:
            raise HTTPException(503, f"Could not inspect the selected dataset. {e}") from e

    @app.get("/api/settings")
    def dataset_settings(request: Request, folder: str, source_id: str):
        from difflib import unified_diff
        from fastapi.responses import JSONResponse

        require_local(request, view=True)
        snapshot = page(source_id, "Refresh the dataset list") if svc.current else None
        if folder not in svc.catalog or (snapshot is None and source_id):
            raise HTTPException(409, "Refresh the dataset list")

        def settings(run):
            describe = getattr(models.get(run.model), "dataset_settings", None)
            return describe(run) if describe else None

        try:
            selected = snapshot if snapshot and folder == snapshot.run.path else open_run(folder)
            result = settings(selected.run)
            if result and snapshot and selected is not snapshot:
                original = settings(snapshot.run)
                if original:
                    result["diff"] = "".join(unified_diff(
                        original["raw"].splitlines(True), result["raw"].splitlines(True),
                        fromfile="Current", tofile="Selected"))
        except Exception as e:
            raise HTTPException(503, "Could not read dataset settings") from e
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.get("/api/run")
    def run_info(request: Request, response: Response, source_id: str = ""):
        """A page's own snapshot of the run it had open (a browser reload), else of the one
        opened last (a public demo: the first run given)."""
        if svc.current is None:
            return JSONResponse(dict(detail="Open a dataset first", welcome=True), 409)
        last = pages.get(source_id) or (svc.first if public.ACTIVE else svc.current)
        if "start" not in last.info:
            last.info["start"] = first_echo(last.run, last.fields, last.info["refl"])
        info = dict(last.info, source=uuid.uuid4().hex)
        if public.ACTIVE:
            for gone in public.sweep(svc.watching):
                svc.drop(gone)
            visitor = request.cookies.get(VISITOR) or uuid.uuid4().hex
            if not public.open_session(info["source"], visitor):
                return JSONResponse(dict(detail=f"The demo is busy: {public.MAX_SESSIONS} visitors "
                                         "are using it. Try again in a few minutes.", busy=True),
                                    503, headers={"Retry-After": "60"})
            response.set_cookie(VISITOR, visitor, httponly=True, samesite="lax")
        return add_page(replace(last, info=info, series={},
                                meshes=deque(maxlen=last.meshes.maxlen), reference=None, pair_alignment=None,
                                collection=None, alignment=None, panels={})).info

    @app.post("/api/open")
    def open_first(request: Request, folder: str):
        """The first dataset of a service started without one (the welcome browser).
        A discovered folder, or (a private local session only) a typed run path."""
        from ...registry import is_run
        with refresh_lock:
            if svc.current is not None:
                raise HTTPException(409, "A dataset is already open. Reload this page.")
            if folder not in svc.catalog:
                require_local(request)
                folder = os.path.abspath(config.expand(folder))
                if not is_run(folder):
                    raise HTTPException(404, "No dataset found in that folder")
            try:
                add_page(open_run(folder))
            except Exception as e:
                raise HTTPException(503, f"Could not open the dataset. {e}") from e
            svc.catalog.add(svc.current.run.path)
            return svc.current.info

    @app.get("/api/geo")
    def geo_context(source_id: str):
        from .. import geography
        snapshot = page(source_id, "The service reopened the run. Reload this page to continue.")
        return geography.describe(snapshot.run)

    @app.get("/api/panel-times")
    def panel_times(request: Request, source_id: str, folder: str):
        primary = page(source_id)
        info = panel_run(request, primary, folder).info
        return dict(times=info["times"], time_labels=info["time_labels"])

    @app.post("/api/refresh")
    def refresh(request: Request, source_id: str, folder: str | None = None):
        if public.ACTIVE and folder is None:  # (reloading a run: off; switching runs: on)
            raise HTTPException(403, public.WHY)
        with refresh_lock:
            old = page(source_id, "Run already refreshed. Reload this page.")
            if folder is not None and folder not in svc.catalog:
                raise HTTPException(404, "Select a discovered dataset")
            try:
                new = open_run(folder or old.run.path)
                new.info["start"] = first_echo(new.run, new.fields, new.info["refl"]) if folder else 0
            except Exception as e:
                raise HTTPException(503, f"Could not refresh the run. {e}") from e
            pages.pop(source_id, None)
            if public.ACTIVE:  # (the visitor's place moves to the new page)
                public.open_session(new.info["source"], request.cookies.get(VISITOR))
                public.close_session(source_id)
            add_page(new)
            if all(p.run is not old.run for p in list(pages.values())):  # (no other page has it)
                old.fields.clear_planes()
                old.run.clear_cache()
            return new.info

    @app.post("/api/user-fields")
    def edit_user_field(request: Request, edit: user_fields.Edit, source_id: str = ""):
        """Check, save or delete one of your fields (Explore's field browser). A save or
        delete answers the open run's updated field list."""
        if edit.action != "check":
            require_local(request)
        snapshot = page(source_id) if source_id else svc.current
        with nullcontext() if edit.action == "check" else refresh_lock:
            try:
                result = user_fields.apply(snapshot.fields, edit)
            except (ValueError, OSError) as e:
                raise HTTPException(422, str(e)) from e
            if edit.action != "check":
                snapshot.fields.sync_user()
                snapshot.info["fields"], snapshot.info["user_off"] = field_list(snapshot.fields, tracked=True)
                result.update(fields=snapshot.info["fields"], user_off=snapshot.info["user_off"])
        return result
