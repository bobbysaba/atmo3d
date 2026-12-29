"""GET or POST /api/map: one update of a map, section or 3D scene."""

import math
import queue

from fastapi import HTTPException, Query, Request
from fastapi.responses import Response

from .. import levels as surfaces, probability, regional, streams as flow3d
from ...core import vectors
from ...core.run import Cancelled, MissingAtTime
from ..analysis import Analysis
from ..maps import MoreContours, MoreWinds, Wind, compute_map, levels_ok, pack
from ..sections import section_points
from ..service import match_outputs, require_local, scheduled
from ..transfer import Palette


def register(app, svc):
    (page, panel_run, check_files, check_output, streams) = (
        svc.page, svc.panel_run, svc.check_files, svc.check_output, svc.streams)

    @app.post("/api/map")
    @app.get("/api/map")
    @scheduled()
    def map_(request: Request, t: int, analysis: Analysis | None = None, fill: str | None = None, fk: str = "0", contour: str | None = None, ck: str = "0",
             levels: str = "5, 15, 25", contours: str = "", view: str = "", maxpix: int = 900,
             iso: float = 10., sigma: float = 0., line: str = "", section: str | None = None, section_style: str = "", scene_box: str = "", mask: str = "", low: float | None = None, high: float | None = None,
             fog: str | None = None, opacity: float = .8, arrows: str | None = None,
             arrow_ref: float = Query(20.0, ge=0.01, allow_inf_nan=False),
             ztop: float = Query(15.0, gt=0, le=40), floor_z: float = Query(0.0, ge=0, le=40),
             fog_cmap: Palette | None = None, fog_low: float | None = None, fog_high: float | None = None,
             stream: str = "", cmap: Palette | None = None, log: bool = False, wind: str | None = None, wk: str = "0", vector: str = "wind", winds: str = "",
             res: int = Query(0, ge=0, le=8), iso_field: str | None = None, floor: str | None = None,
             storm_u: float | None = None, storm_v: float | None = None,
             alignment_id: str | None = None, minimum_percent: float | None = None,
             ensemble_id: str | None = None, subset: str = "", stat: str = "mean", minimum: int = 1,
             threshold: float = 0., above: bool = True, percentile: float = 90.,
             radius_km: float = 0., past_minutes: float = 0., region_box: str = "",
             events: list[int] | None = Query(None), netcdf: bool = False,
             triptych: bool = False, shared_low: float | None = None, shared_high: float | None = None,
             shared_cmap: Palette | None = None,
             reference_id: str | None = None, reference_t: int | None = None, percent: bool = False,
             panel_events: list[float] | None = Query(None), panel_tolerance: float | None = None,
             panel_folder: str | None = None, mode: str = "map", session: str = "", rev: int = 0, source_id: str | None = None,
             shuffle: bool = False, delta: bool = False):
        primary = snapshot = svc.current if source_id is None else page(
            source_id, "The service reopened the run. Reload this page to continue.")
        source = primary.info["source"]
        requested_t = t
        if panel_tolerance is not None and (not math.isfinite(panel_tolerance) or panel_tolerance < 0):
            raise HTTPException(422, "Choose a finite nonnegative matching tolerance in seconds")
        if panel_folder is None and (panel_events is not None or panel_tolerance is not None):
            raise HTTPException(422, "Choose a linked dataset for time matching")
        if panel_folder is not None:
            from ...figures.spec import tindex

            if (source_id != source or mode != "map" or line or reference_id is not None
                    or ensemble_id is not None or netcdf or triptych or events is not None):
                raise HTTPException(422, "Choose a single linked map and the svc.current run")
            snapshot = panel_run(request, primary, panel_folder)
            check_output(primary, requested_t)
            target = primary.info["times"][requested_t]
            if panel_events is not None:
                if len(panel_events) != 2 or any(
                        event not in member.info["times"] for event, member in zip(panel_events, (primary, snapshot))):
                    raise HTTPException(422, "Choose an available event output in each linked run")
                target = (target - panel_events[0]) + panel_events[1]
            t = tindex(snapshot.run, target, tolerance=1.0 if panel_tolerance is None else panel_tolerance)
            if t is None:
                return Response(status_code=204)
        run, F = snapshot.run, snapshot.fields
        try:
            fk, ck, wk = map(surfaces.read, (fk, ck, wk))
            for k in (fk, ck):
                surfaces.split(run, k)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

        def check_frame(index):
            if snapshot is primary:
                check_output(primary, index)
            else:
                check_files(snapshot, index)
                check_output(primary, requested_t)

        bounds = None
        if low is not None or high is not None:
            if low is None or high is None or not low < high or not math.isfinite(high - low):
                raise HTTPException(422, "Choose finite bounds with minimum below maximum")
            bounds = (low, high)
        if not math.isfinite(iso) or not 0 <= sigma <= 5:
            raise HTTPException(422, "Expected a finite threshold and smoothing between 0 and 5 cells")
        if mode == "scene" and not run.sampled:
            raise HTTPException(422, "3D needs a grid, or data that can be sampled at any height")
        if mode == "section" and (not line or analysis or ensemble_id is not None or reference_id is not None
                                  or netcdf or wind or winds or contours or mask):
            raise HTTPException(422, "A section request needs a transect without map layers")
        if mode not in ("map", "linked", "scene", "section"):
            raise HTTPException(422, "unknown display mode")

        def progress(stage):
            cancelled = request.state.cancelled()
            updates = streams.get(session)
            if updates is not None:
                try:
                    updates.put_nowait(dict(rev=rev, stage="cancelled" if cancelled else stage))
                except queue.Full:
                    pass
            if cancelled:
                raise HTTPException(499, "request cancelled")

        # A scene-only request explicitly omits both map layers.
        if mode != "scene" or fill != "" or contour != "" or analysis or ensemble_id or reference_id:
            fill = fill or snapshot.info["fill"]
        if contour is None:
            contour = snapshot.info["contour"]
        check_frame(t)
        for n in (fill, contour):
            if n and n not in F:
                raise HTTPException(404, f"no field {n}")
        more = []
        if contours:
            try:
                more = MoreContours.validate_json(contours)
            except ValueError as e:
                raise HTTPException(422, "Expected at most four further contours, each a field, level and levels") from e
            if not contour:
                raise HTTPException(422, "Further contours follow a first contour")
        for i, (n, lv) in enumerate([(contour, levels), *((c.field, c.levels) for c in more)], 1):
            if n and i > 1 and n not in F:
                raise HTTPException(422, f"Contour {i}: no field {n}")
            if n and not levels_ok(lv):
                raise HTTPException(422, f"Contour {i}: use numbers separated by commas, start:stop:step or auto")
        if snapshot is not primary:
            for name in (fill, contour, *(c.field for c in more)):
                if name and name in primary.fields:
                    original, linked = primary.fields[name], F[name]
                    if (original.units, original.ndim) != (linked.units, linked.ndim):
                        raise HTTPException(422, f"Linked field {name} has different units or dimensions")
        outputs = []
        reduction = None
        if analysis:
            if ensemble_id or reference_id or netcdf:
                raise HTTPException(422, "End comparison before applying map analysis")
            try:
                F, fill = analysis.bind(F, fill)
                outputs = analysis.outputs(run, t)
                if analysis.reduce:
                    reduction = analysis.reduce.model_dump()
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
            for index in outputs:
                check_frame(index)
        if netcdf and (ensemble_id is None or mode != "map" or contour or more or line or wind or winds):
            raise HTTPException(422, "Export a single ensemble fill")
        if events is not None and ensemble_id is None and reference_id is None:
            raise HTTPException(422, "Event matching requires a comparison or ensemble")
        if alignment_id is not None and ensemble_id is None and reference_id is None:
            raise HTTPException(422, "Storm alignment requires a comparison or ensemble")
        ensemble = None
        if ensemble_id is not None:
            require_local(request)
            group = snapshot.collection
            if group is None or group[0] != ensemble_id or source_id != source:
                raise HTTPException(409, "Select the ensemble again")
            total = len(group[1]) + 1
            aligned = snapshot.alignment if alignment_id is not None else None
            if alignment_id is not None and (aligned is None or alignment_id != aligned[0]):
                raise HTTPException(409, "Reload member tracks")
            offsets = aligned[1] if aligned else None
            if minimum_percent is not None:
                if not 0 < minimum_percent <= 100:
                    raise HTTPException(422, "Minimum coverage must be above 0 and at most 100%")
                minimum = math.ceil(total * minimum_percent / 100)
            if (reference_id is not None or stat not in ("mean", "median", "min", "max", "sd",
                    "iqr", "percentile", "prob", "count") or not 1 <= minimum <= total
                    or not math.isfinite(threshold) or not 0 <= percentile <= 100):
                raise HTTPException(422, "Invalid ensemble statistic or limits")
            if (not math.isfinite(radius_km) or radius_km < 0 or not math.isfinite(past_minutes * 60)
                    or past_minutes < 0 or (radius_km and region_box)
                    or (stat != "prob" and (radius_km or past_minutes or region_box))):
                raise HTTPException(422, "Invalid probability window")
            spacing = region = None
            if radius_km:
                if not snapshot.info["uniform_grid"]:
                    raise HTTPException(422, "Circular neighborhoods require a uniform horizontal grid")
                spacing = (run.dy / 1000, run.dx / 1000)
            if region_box:
                try:
                    region = regional.Region(source=source, field=fill, level=0,
                                             box=region_box.split(",")).region(snapshot.info)
                except ValueError as e:
                    raise HTTPException(422, str(e)) from e
            decisions = [] if offsets is not None or events is not None else None
            evaluated = []
            if subset:
                try:
                    rule = regional.Subset.model_validate_json(subset)
                    if rule.source != source:
                        raise ValueError("Diagnostic belongs to a different run")
                    area = rule.region(snapshot.info)
                except ValueError as e:
                    raise HTTPException(422, str(e)) from e
                decisions = []
            matched = []
            members = [snapshot, *group[1]]
            outputs = match_outputs(members, t, events)
            for member, mt in zip(members, outputs):
                if mt is None:
                    if decisions is not None:
                        decisions.append(dict(status="no matching output"))
                    continue
                if offsets is not None and mt not in offsets.get(member.run.path, {}):
                    decisions.append(dict(status="no storm fix"))
                    continue
                if subset:
                    progress(f"Filtering member {len(decisions) + 1} of {total}")
                    check_files(member, mt)
                    evaluated.append((member, mt))
                    try:
                        result = rule.evaluate(member.fields, F, mt, area)
                    except MissingAtTime:
                        result = dict(status="diagnostic unavailable")
                    decisions.append(result)
                    if result["status"] != "included":
                        continue
                elif decisions is not None:
                    decisions.append(dict(status="included"))
                if (fill not in member.fields or member.fields[fill].units != F[fill].units
                        or member.fields[fill].ndim != F[fill].ndim):
                    raise HTTPException(422, f"Incompatible field in {member.run.name}")
                indices = probability.trailing(member.run.times, mt, past_minutes) if past_minutes else [mt]
                if offsets is not None:
                    indices = [i for i in indices if i in offsets[member.run.path]]
                for index in indices:
                    check_files(member, index)
                matched.append((member, indices))
            if events is not None:
                for decision, member, mt in zip(decisions, members, outputs):
                    if mt is not None:
                        decision["time"] = member.run.time_label(mt)
            ensemble = matched, dict(stat=stat, export=netcdf, offsets=offsets, decisions=decisions, minimum=minimum, above=above,
                                     threshold=threshold, percentile=percentile, spacing=spacing,
                                     radius=radius_km, minutes=past_minutes, region=region), total
        reference = pair = None
        if triptych:
            if reference_id is None or mode != "map":
                raise HTTPException(422, "Three-map comparison requires a reference and map mode")
            shared = None
            if shared_low is not None or shared_high is not None:
                if (shared_low is None or shared_high is None or shared_low >= shared_high
                        or not math.isfinite(shared_high - shared_low)):
                    raise HTTPException(422, "Choose increasing finite A and B bounds")
                shared = shared_low, shared_high
            pair = shared, shared_cmap
        if reference_id is not None:
            require_local(request, view=True)
            other = snapshot.reference
            if source_id != source or other is None or other.info["source"] != reference_id:
                raise HTTPException(409, "Select the comparison dataset again")
            if (fill not in other.fields or other.fields[fill].units != F[fill].units
                    or other.fields[fill].ndim != F[fill].ndim):
                raise HTTPException(422, "Reference field missing or incompatible")
            if reference_t is not None and events is not None:
                raise HTTPException(422, "Choose fixed or event-relative matching")
            bt = reference_t if reference_t is not None else match_outputs([snapshot, other], t, events)[1]
            if bt is None:
                raise HTTPException(422, "No reference output within one second of the requested time")
            check_files(other, bt)
            paired = snapshot.pair_alignment if alignment_id is not None else None
            if alignment_id is not None and (paired is None or paired[0] != alignment_id):
                raise HTTPException(409, "Reload comparison tracks")
            reference = other, bt, percent, paired[1] if paired else None
        motion = None
        frames = snapshot.info["wind_frames"]
        if storm_u is not None or storm_v is not None:
            if (snapshot.info["track_metrics"] is None or storm_u is None or storm_v is None
                    or not math.isfinite(storm_u) or not math.isfinite(storm_v)):
                raise HTTPException(422, "Expected finite tracked ground motion in m/s")
            motion = (storm_u, storm_v)
            if snapshot.info["storm_winds"]:
                frames = [*frames, "storm"]
        if fog is not None or arrows is not None:
            if mode != "scene" or not snapshot.info["scene_layers"]:
                raise HTTPException(422, "Volume and surface arrows require a three-dimensional grid")
            if fog is not None and (not fog or fog not in F or F[fog].ndim != 3 or not 0 <= opacity <= 1):
                raise HTTPException(422, "Invalid volume field or opacity")
            if arrows is not None and arrows not in frames:
                raise HTTPException(422, "Unavailable surface wind frame")
        fog_range = None
        if fog_low is not None or fog_high is not None:
            if fog_low is None or fog_high is None or not fog_low < fog_high or not math.isfinite(fog_high - fog_low):
                raise HTTPException(422, "Choose a finite volume range with minimum below maximum")
            fog_range = fog_low, fog_high
        seeds = None
        if stream:
            if mode != "scene":
                raise HTTPException(422, "Streamlines require a 3D scene")
            try:
                seeds = flow3d.Seeds.model_validate_json(stream)
                seeds.check(dict(snapshot.info, wind_frames=frames))
            except ValueError as e:
                raise HTTPException(422, "Invalid streamline settings, grid or seed box") from e
        try:
            first_wind = [Wind(frame=wind, k=wk, vector=vector)] if wind is not None else []
            more_winds = MoreWinds.validate_json(winds) if winds else []
        except ValueError as e:
            raise HTTPException(422, "Expected a vector and at most three further ones, each a frame, level and vector") from e
        for w in first_wind + more_winds:
            if w and (w.frame not in frames or w.k in ("max", "min") or isinstance(w.k, int) and not 0 <= w.k < run.nk):
                raise HTTPException(422, "Unavailable wind frame or level")
            if w and w.vector not in vectors.options(F).values():
                raise HTTPException(422, f"This run has no {w.vector!r} vector fields")
        if floor is not None and (mode != "scene" or floor not in F):
            raise HTTPException(422, "Invalid scene floor field")
        if mode == "scene" and (not (iso_field or contour) or (iso_field or contour) not in F
                                or F[iso_field or contour].ndim != 3):
            raise HTTPException(422, "Choose a three-dimensional surface field")
        if section is not None and not line:
            raise HTTPException(422, "A section field needs a transect")
        if line and section is None:
            if not contour or F[contour].ndim != 3:  # (as before the section field)
                raise HTTPException(422, "choose a three-dimensional contour field")
        elif line and (section not in F or F[section].ndim != 3):
            raise HTTPException(422, f"Section field {section!r} is not an available three-dimensional field")
        if mode == "section":
            section, fill, contour = section or contour, "", ""
        if line and not snapshot.info["scene_layers"]:
            raise HTTPException(422, "Sections need a three-dimensional grid, or data that can be sampled at any height")
        try:
            endpoints = tuple(map(float, line.split(","))) if line else None
            if endpoints:
                section_points(run, endpoints)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        fill_mask = None
        if mask:
            from ..masks import FillMask
            try:
                fill_mask = FillMask.model_validate_json(mask)
                fill_mask.check(run, F)
            except ValueError as e:
                raise HTTPException(422, f"Invalid mask: {e}") from e
            if mode != "scene" and not fill:
                raise HTTPException(422, "A mask applies to a map fill or a 3D surface")
            if mode == "scene" and F[fill_mask.field].ndim not in ((2, 3) if run.grid else (3,)):
                raise HTTPException(422, "A surface mask needs a 2D or 3D field on the grid, or a 3D field of the sweeps")
        layered = None
        if section_style:
            from ..sections import SectionStyle
            if not line:
                raise HTTPException(422, "Section settings need a transect")
            try:
                style = SectionStyle.model_validate_json(section_style)
                style.check(F, frames)
            except ValueError as e:
                raise HTTPException(422, f"Invalid section settings: {e}") from e
            minus = None
            if style.minus is not None:
                m = style.minus
                if m.source is None:
                    if m.t is None or not 0 <= m.t < len(run.times):
                        raise HTTPException(422, "Choose the output to subtract")
                    check_frame(m.t)
                    minus = F, m.t
                else:
                    other = snapshot.reference
                    if other is None or other.info["source"] != m.source:
                        raise HTTPException(409, "Select the comparison dataset again")
                    bt = m.t if m.t is not None else match_outputs([snapshot, other], t, events)[1]
                    if bt is None or not 0 <= bt < len(other.run.times):
                        raise HTTPException(422, "No comparison output within one second of this time")
                    check_files(other, bt)
                    minus = other.fields, bt
            layered = style, minus
        try:
            v = tuple(float(x) for x in view.split(",")) if view else None
            if v and (len(v) != 4 or not all(map(math.isfinite, v))):
                raise ValueError
        except ValueError as e:
            raise HTTPException(422, "expected four finite view coordinates") from e
        scene_bounds = None
        if scene_box:
            try:
                x0, x1, y0, y1 = map(float, scene_box.split(","))
                w, e, south, north = snapshot.info["extent"]
                if mode != "scene" or not (w <= x0 < x1 <= e and south <= y0 < y1 <= north):
                    raise ValueError
                if run.grid:
                    i, j = run.ij(x0, y0)
                    k, l = run.ij(x1, y1)
                    if i == k or j == l:
                        raise ValueError
                scene_bounds = x0, x1, y0, y1
            except ValueError as e:
                raise HTTPException(422, "Select a 3D area spanning at least two grid points on each axis") from e
        try:
            if netcdf:
                v, maxpix = None, max(run.ni, run.nj)
            head, arrays = compute_map(run, F, t, fill, fk, contour, ck, levels, v, maxpix,
                                       mode, progress, [(c.field, c.k, c.levels) for c in more], iso, sigma, endpoints, bounds, cmap, wind, wk, iso_field, seeds, fog, opacity, arrows, motion, reference, ensemble, reduction, pair,
                                       request.state.cancelled, section, layered,
                                       fill_mask, scene_bounds, snapshot.meshes, floor, arrow_ref=arrow_ref, vector=vector, res=res, winds=more_winds,
                                       ztop=ztop, floor_z=floor_z, fog_style=(fog_cmap, fog_range), log=log)
            progress("packing")
        except HTTPException:
            raise
        except Cancelled as e:
            raise HTTPException(499, "request cancelled") from e
        except MissingAtTime as e:
            raise HTTPException(404, str(e)) from e
        except Exception as e:  # (shown where the map is, with the details)
            raise HTTPException(500, f"{type(e).__name__}: {e}") from e
        check_frame(t)
        if layered and layered[1]:
            minus_fields, minus_t = layered[1]
            ref = snapshot.reference
            if minus_fields is F:
                check_frame(minus_t)
            elif ref is None or ref.fields is not minus_fields:
                raise HTTPException(409, "Section reference changed")
            else:
                check_files(ref, minus_t)
        if analysis:
            for index in outputs:
                check_frame(index)
            layer = head["layers"][0]
            layer["analysis"] = analysis.model_dump(exclude_none=True)
            if outputs and layer["used"] != len(outputs):
                layer["label"] += f" of {len(outputs)} requested"
        if ensemble:
            for member, mt in evaluated:
                check_files(member, mt)
            for member, indices in matched:
                for index in indices:
                    check_files(member, index)
            if group is not snapshot.collection or (aligned and aligned is not snapshot.alignment):
                raise HTTPException(409, "Ensemble changed")
        if reference:
            other, bt, _, _ = reference
            check_files(other, bt)
            if other is not snapshot.reference or (paired and paired is not snapshot.pair_alignment):
                raise HTTPException(409, "Comparison dataset or tracks changed")
        if events is not None:
            dt = float(run.times[t]) - float(run.times[events[0]])
            head["layers"][0]["label"] += f" · event {dt:+g} s"
        if netcdf:
            from .. import ensemble_export

            content = ensemble_export.netcdf(head, arrays, members, outputs, matched, ensemble[1],
                                             events, subset, region_box, minimum_percent)
            return Response(content, media_type="application/x-netcdf",
                            headers={"Cache-Control": "no-store",
                                     "Content-Disposition": f'attachment; filename="ensemble-{stat}-{t}.nc"'})
        if panel_folder is not None:
            head.update(panel_folder=panel_folder, panel_t=t, panel_source=snapshot.info["source"],
                        panel_target=target, panel_events=panel_events, t=requested_t)
        head.update(source=source, session=session, rev=rev)
        shuffle = shuffle and "gzip" in request.headers.get("accept-encoding", "")
        return Response(pack(head, arrays, shuffle=shuffle, delta=delta), media_type="application/octet-stream")
