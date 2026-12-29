"""Values of a run beside its map: series, distributions, soundings, parcels, storm tracks, tools."""

import numpy as np
from fastapi import HTTPException, Request
from fastapi.responses import Response

from .. import parcels, regional, soundings, tools, tracking
from ...core.run import FileBusy, MissingAtTime, ahead, ahead_width, check_cancelled, file_key
from ...core.services import pdecomp
from ..maps import difference, pack
from ..service import compatible, match_outputs, require_local, scheduled


def register(app, svc):
    (page, is_open, check_files, check_output, regional_run, refresh_lock, bulk, speculative) = (
        svc.page, svc.is_open, svc.check_files, svc.check_output, svc.regional_run,
        svc.refresh_lock, svc.bulk, svc.speculative)

    @app.post("/api/updraft")
    def measure_updraft(request: Request, query: tracking.Updraft):
        snapshot = regional_run(request, query)
        check_output(snapshot, query.t)
        try:
            result = query.measure(snapshot)
        except FileBusy as e:
            raise HTTPException(409, str(e)) from e
        except (MissingAtTime, OSError, ValueError, RuntimeError) as e:
            raise HTTPException(422, str(e)) from e
        check_output(snapshot, query.t)
        return result

    @app.post("/api/track")
    @scheduled(bulk)
    def edit_track(request: Request, query: tracking.Edit):
        snapshot = regional_run(request, query)
        try:
            return query.apply(snapshot, check_output)
        except FileBusy as e:
            raise HTTPException(409, str(e)) from e
        except (MissingAtTime, OSError, ValueError, RuntimeError) as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/distribution")
    @scheduled(bulk)
    def distribution(request: Request, query: regional.Distribution):
        snapshot = regional_run(request, query)
        check_output(snapshot, query.t)
        try:
            result = query.summary(snapshot.fields, query.region(snapshot.info))
        except FileBusy as e:
            raise HTTPException(409, str(e)) from e
        except (MissingAtTime, OSError, ValueError, RuntimeError) as e:
            raise HTTPException(422, str(e)) from e
        check_output(snapshot, query.t)
        return result

    @app.post("/api/series")
    @scheduled(bulk)
    def regional_series(request: Request, query: regional.Series):
        snapshot = regional_run(request, query)
        check_output(snapshot, query.start)
        values = []
        nk = snapshot.run.nk
        made = {}
        if query.time_height and (query.field not in snapshot.fields or snapshot.fields[query.field].ndim != 3):
            raise HTTPException(422, "Time–height profiles need a three-dimensional field")
        try:
            region = query.region(snapshot.info)
            times = range(query.start, min(query.start + 8, len(snapshot.run.times)))
            for t in times:
                check_output(snapshot, t)
            made = query.compute(snapshot.run, snapshot.fields, region, times, snapshot.series,
                                 request.state.cancelled)
            if query.time_height and not made:  # (read level by level: one output a request)
                times = times[:1]

            def sample(t):
                check_cancelled()
                check_output(snapshot, t)
                if t in made:
                    return made[t]
                try:
                    return (query.profile(snapshot.fields, t, region, nk) if query.time_height
                            else query.reduce(query.sample(snapshot.fields, t, region)))
                except MissingAtTime:
                    return [None] * nk if query.time_height else None

            width = 0 if len(made) == len(times) or len(times) == 1 else \
                ahead_width(snapshot.run, query.read_bytes(snapshot.fields), cap=len(times))
            for t, value in ahead(sample, times, width):
                check_output(snapshot, t)
                values.append(value)
        except FileBusy as e:
            raise HTTPException(409, str(e)) from e
        except (OSError, ValueError, RuntimeError) as e:
            raise HTTPException(422, str(e)) from e
        return values

    @app.post("/api/ensemble/series")
    @scheduled(bulk)
    def ensemble_series(request: Request, query: regional.EnsembleSeries):
        snapshot = regional_run(request, query)
        group = snapshot.collection
        if group is None or query.ensemble_id != group[0]:
            raise HTTPException(409, "Select the ensemble again")
        check_output(snapshot, query.start)
        members = [snapshot, *group[1]]
        if query.minimum > len(members):
            raise HTTPException(422, "Minimum coverage exceeds ensemble size")
        rows, matches = sample_series(request, members, query, group)
        return dict(query.summarize(rows), matches=matches)

    @app.post("/api/reference/series")
    @scheduled(bulk)
    def paired_series(request: Request, query: regional.PairedSeries):
        snapshot = regional_run(request, query)
        other = snapshot.reference
        if other is None or other.info["source"] != query.reference_id:
            raise HTTPException(409, "Select the comparison dataset again")
        check_output(snapshot, query.start)
        if query.reference_t is not None and query.events is not None:
            raise HTTPException(422, "Choose fixed or event-relative matching")
        if query.reference_t is not None:
            check_files(other, query.reference_t)
        rows, matches = sample_series(request, [snapshot, other], query, None)
        a, b = np.asarray(rows, dtype=float)
        delta = difference(a, b, query.percent)
        return dict(members=rows, matches=matches,
                    values=np.where(np.isfinite(delta), delta, None).tolist())

    def sample_series(request, members, query, group):
        snapshot = members[0]
        rows = [[] for _ in members]
        matches = [[] for _ in members]
        try:
            if query.follow:  # (the track belongs to the open run alone)
                raise ValueError("A region around the storm is for the open run's own plots")
            region = query.region(snapshot.info)
            if group is None and not query.compatible(members[1].fields, snapshot.fields):
                raise ValueError("Reference field or condition missing or incompatible")
            if group is None and not compatible(snapshot.run, members[1].run):
                raise ValueError("Paired plots need matching grids")
            profile = group is None and query.time_height
            if profile and snapshot.fields[query.field].ndim != 3:
                raise ValueError("Time–height requires a 3D field")
            nk = snapshot.run.nk
            rule = query.subset if group is not None else None
            if rule:
                if rule.source != query.source:
                    raise ValueError("Diagnostic belongs to a different run")
                area = rule.region(snapshot.info)
            batch = 1 if profile else max(1, 16 // len(members))

            def matched(t):
                return ([t, query.reference_t] if group is None and query.reference_t is not None
                        else match_outputs(members, t, query.events))

            made = [{} for _ in members]
            if group is None:
                near = range(query.start, min(query.start + 8, len(snapshot.run.times)))
                for i, member in enumerate(members):
                    if not query.compatible(member.fields, snapshot.fields):
                        continue
                    wanted = sorted({m[i] for m in map(matched, near) if m[i] is not None})
                    for mt in wanted:
                        check_files(member, mt)
                    made[i] = query.compute(member.run, member.fields, region, wanted, member.series,
                                            request.state.cancelled)
                if all(made):
                    batch = 8
            stop = min(query.start + batch, len(snapshot.run.times))

            def sample(item):
                check_cancelled()
                member, mt, ready = item
                missing = [None] * nk if profile else None
                if mt is None or not query.compatible(member.fields, snapshot.fields):
                    return missing
                check_files(member, mt)
                if mt in ready:
                    return ready[mt]
                try:
                    if rule and rule.evaluate(member.fields, snapshot.fields, mt, area)["status"] != "included":
                        return missing
                    if profile:
                        return query.profile(member.fields, mt, region, nk)
                    return query.reduce(query.sample(member.fields, mt, region))
                except MissingAtTime:
                    return missing
                finally:
                    check_files(member, mt)

            cost = query.read_bytes(snapshot.fields) + (rule.read_bytes(snapshot.fields) if rule else 0)
            width = ahead_width(snapshot.run, cost, cap=min(8, len(members)))
            for t in range(query.start, stop):
                check_output(snapshot, t)
                for i, ((member, mt, _), value) in enumerate(ahead(sample, zip(members, matched(t), made), width)):
                    matches[i].append(member.run.time_label(mt) if mt is not None else None)
                    rows[i].append(value)
                check_output(snapshot, t)
                if group is None and members[1] is not snapshot.reference:
                    raise HTTPException(409, "Reference changed")
                if group is not None and group is not snapshot.collection:
                    raise HTTPException(409, "Ensemble changed")
        except FileBusy as e:
            raise HTTPException(409, str(e)) from e
        except (OSError, ValueError, RuntimeError) as e:
            raise HTTPException(422, str(e)) from e
        return rows, matches

    def preload(request, snapshot, t, names, ahead):
        """Read whole native volumes speculatively: False when they
        would not fit (twice over when ahead), on a newer request or on a read error."""
        check_output(snapshot, t)
        run = snapshot.run
        # (with no grid, as a radar's sweeps, the views read whole volumes in any case)
        if not names or (run.grid and not soundings.volumes_fit(run, names, ahead)):
            return False

        def cancelled():
            return not is_open(snapshot) or request.state.cancelled()

        if cancelled():
            return False
        check_output(snapshot, t)
        try:
            loaded = run.load_volumes(names, t, cancelled=cancelled)
        except (FileBusy, MissingAtTime, ValueError, OSError):
            return False
        check_output(snapshot, t)
        return loaded

    @app.post("/api/soundings/preload")
    @scheduled(speculative)
    def preload_soundings(request: Request, source: str, t: int, ahead: bool = False):
        require_local(request)
        snapshot = page(source, "Run changed. Refresh before sampling.")
        if not snapshot.info["capabilities"].get("soundings"):
            raise HTTPException(422, "Soundings unavailable")
        return preload(request, snapshot, t, soundings.volume_names(snapshot.run), ahead)

    @app.post("/api/preload")
    @scheduled(speculative)
    def preload_fields(request: Request, source: str, t: int, fields: str, ahead: bool = False):
        """The native volumes behind 3D fields (a section's), as preload above."""
        require_local(request)
        snapshot = page(source, "Run changed. Refresh before sampling.")
        F = snapshot.fields
        names = []
        for name in fields.split(","):
            if name not in F:
                raise HTTPException(404, f"no field {name}")
            if F[name].ndim == 3:
                names += F.native_deps(name)
        return preload(request, snapshot, t, list(dict.fromkeys(names)), ahead)

    @app.post("/api/soundings")
    @scheduled()
    def soundings_plot(request: Request, query: soundings.Comparison):
        snapshot = page(query.source, "Run changed. Refresh before sampling.")
        if not snapshot.info["capabilities"].get("soundings"):
            raise HTTPException(422, "Soundings unavailable")
        for point in query.points:
            check_output(snapshot, point.t)
        try:
            result = soundings.compare(snapshot.run, query, snapshot.sample)
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e
        for point in query.points:
            check_output(snapshot, point.t)
        return result

    def tool_answer(ask, snapshot=None):
        try:
            result = tools.answer(ask, snapshot)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except FileBusy as e:
            raise HTTPException(409, str(e)) from e
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e
        if result.get("open"):
            svc.catalog.add(result["open"])  # (a run the data type made or fetched: may be opened)
        return result

    @app.post("/api/tool")
    @scheduled()
    def package_tool(request: Request, ask: tools.ToolAsk):
        """A data type's own tool on the open run (core.tools)."""
        if ask.action:
            require_local(request)
        snapshot = page(ask.source, "Run changed. Reload the page.")
        check_output(snapshot, ask.t)
        return tool_answer(ask, snapshot)

    @app.post("/api/source")
    @scheduled()
    def package_source(request: Request, ask: tools.Ask):
        """A data type's own way to get a run, for the dataset browser (core.tools)."""
        require_local(request)
        return tool_answer(ask)

    @app.get("/api/parcels/choices")
    def parcel_choices(source_id: str):
        snapshot = page(source_id, "Run changed. Refresh before choosing filters.")
        try:
            return parcels.choices(parcels.native(snapshot))
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/parcels/select")
    @scheduled()
    def select_parcels(request: Request, pick: parcels.Pick):
        snapshot = page(pick.source, "Run changed. Refresh before selecting parcels.")
        check_output(snapshot, pick.t)
        try:
            result = parcels.select(snapshot, pick)
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e
        check_output(snapshot, pick.t)
        return result

    @app.post("/api/parcels/export")
    @scheduled(bulk)
    def parcel_export(request: Request, query: parcels.Export):
        """The IDs' trajectories written to a file on this machine (beside the run's
        saved parcel sets); 409 when that file exists and overwrite is false."""
        require_local(request)
        snapshot = page(query.source, "Run changed. Refresh before exporting parcels.")
        try:
            result = parcels.export(snapshot, query, request.state.cancelled)
        except FileExistsError as e:
            raise HTTPException(409, dict(exists=str(e))) from e
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e
        if result["cancelled"]:
            raise HTTPException(499, "Export stopped")
        return result

    @app.post("/api/parcels/save")
    def save_parcels(request: Request, query: parcels.Save):
        """The IDs kept on this machine as one of the run's saved parcel sets; 409 when
        that file exists and overwrite is false."""
        require_local(request)
        snapshot = page(query.source, "Run changed. Refresh before saving parcels.")
        try:
            return parcels.save(snapshot, query)
        except FileExistsError as e:
            raise HTTPException(409, dict(exists=str(e))) from e
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/parcels/tendency")
    @scheduled(bulk)
    def parcel_tendency(request: Request, query: parcels.Tendency):
        return history_reply(query)

    @app.post("/api/parcels/history")
    @scheduled(bulk)
    def parcel_history(request: Request, query: parcels.History):
        return history_reply(query)

    def history_reply(request):
        snapshot = page(request.source, "Run changed. Refresh before loading parcels.")
        try:
            head, arrays = parcels.history(snapshot, request)
        except (ValueError, OSError) as e:
            raise HTTPException(422, str(e)) from e
        if not is_open(snapshot):
            raise HTTPException(409, "Run changed while loading parcels.")
        return Response(pack(head, arrays), media_type="application/octet-stream")

    def pressure_run(request, source_id, t):
        require_local(request)
        snapshot = page(source_id, "Run changed. Reload the page.")
        if not snapshot.info["capabilities"].get("pdecomp"):
            raise HTTPException(422, "Pressure decomposition inputs unavailable")
        check_output(snapshot, t)
        return snapshot

    @app.get("/api/pressure")
    def pressure_status(request: Request, source_id: str, t: int):
        run = pressure_run(request, source_id, t).run
        return dict(description=pdecomp.source(run, t)[1], solver=pdecomp.script_name(),
                    writable=pdecomp.writable(run, t), capacity=pdecomp.MAX_TIMES)

    @app.post("/api/pressure")
    def pressure(request: Request, source_id: str, t: int, write: bool = False, redo: bool = False):
        # Keep the selected run and its file versions together through the write.
        if not refresh_lock.acquire(blocking=False):
            raise HTTPException(409, "Refresh or decomposition in progress")
        try:
            snapshot = pressure_run(request, source_id, t)
            run = snapshot.run
            if not redo and pdecomp.reusable(run, t, write):
                return dict(reused=True)
            if write and not pdecomp.writable(run, t):
                raise HTTPException(403, "Output writes disabled or file is read-only")
            try:
                result = pdecomp.compute(run, t, write=write)
            except (OSError, RuntimeError, ValueError) as e:
                raise HTTPException(422, str(e)) from e
            snapshot.fields.forget(t, pdecomp.NAMES)
            snapshot.series.clear()
            if result["wrote"]:
                snapshot.versions[run.files[t]] = file_key(run.files[t])
            elif write:
                raise HTTPException(409, "Computed in memory. Write failed: " + str(result["write_error"]))
            check_output(snapshot, t)
            return dict(reused=False)
        finally:
            refresh_lock.release()
