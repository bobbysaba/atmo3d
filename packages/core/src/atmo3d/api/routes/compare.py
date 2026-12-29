"""What a page compares its run with: a reference, an ensemble, and the tracks that align them."""

import uuid

from fastapi import HTTPException, Request

from .. import tracking
from ...core import track
from ...core.run import FileBusy, MissingAtTime, check_cancelled
from ..service import compatible, match_outputs, place_issue, require_local, scheduled


def register(app, svc):
    (open_run, page, is_open, check_files, refresh_lock, bulk) = (
        svc.open_run, svc.page, svc.is_open, svc.check_files, svc.refresh_lock, svc.bulk)

    @app.post("/api/ensemble")
    def select_ensemble(request: Request, source_id: str, folders: list[str]):
        require_local(request)
        with refresh_lock:
            snapshot = page(source_id, "Refresh the dataset list")
            if not set(folders) <= svc.catalog:
                raise HTTPException(409, "Refresh the dataset list")
            if not folders or len(set(folders + [snapshot.run.path])) != len(folders) + 1:
                raise HTTPException(422, "Choose distinct additional runs")
            members = []
            for folder in folders:
                try:
                    member = open_run(folder)
                except Exception as e:
                    raise HTTPException(503, f"Could not open {folder}") from e
                if not compatible(snapshot.run, member.run):
                    raise HTTPException(422, f"Model grid or levels differ for {folder}")
                members.append(member)
            snapshot.alignment = None
            snapshot.collection = (uuid.uuid4().hex, members)
            return dict(id=snapshot.collection[0], labels=[m.info["time_labels"] for m in members])

    @app.post("/api/ensemble/track")
    @scheduled(bulk)
    def track_members(request: Request, query: tracking.MemberSeed):
        require_local(request)
        snapshot = page(query.source, "Select the ensemble again")
        group, previous = snapshot.collection, snapshot.alignment
        if group is None or group[0] != query.ensemble_id:
            raise HTTPException(409, "Select the ensemble again")
        members = [snapshot, *group[1]]
        x, y = query.point.x, query.point.y
        a, b, c, d = snapshot.info["extent"]
        if not (a <= x <= b and c <= y <= d and
                0 <= query.start <= query.t <= query.end < len(snapshot.run.times)):
            raise HTTPException(422, "Place a fix inside the requested interval and grid")
        seeds = match_outputs(members, query.t, query.events)
        offsets, summary, checked = {}, [], []
        for member, seed in zip(members, seeds):
            if request.state.cancelled():
                raise HTTPException(499, "Tracking cancelled")
            if seed is None:
                summary.append("No matching seed output")
                continue
            info = member.info
            if not info.get("track_metrics"):
                raise HTTPException(422, f"Tracking unavailable for {member.run.path}")
            start, end = query.interval(snapshot.run, member.run, seed)
            try:
                opts = query.options(info, start, end, snap=True)
                if query.metric == "field":
                    field = member.fields[query.field]
                    base = snapshot.fields[query.field]
                    if (field.ndim, field.units) != (base.ndim, base.units):
                        raise ValueError("Tracking field dimensions or units differ")
                for index in range(start, end + 1):
                    check_files(member, index)
                    checked.append((member, index))
                fixes = track.track(member.run, seed, x, y, opts, fields=member.fields)
                if not fixes:
                    summary.append("No valid seed")
                    continue
                result = tracking.MemberTrack(path=member.run.path, model=info["model"],
                                              times=info["times"], fixes=fixes)
                offsets[member.run.path] = result.offsets(info)
                summary.append(f"{info['time_labels'][seed]} · {len(fixes)} fixes")
            except FileBusy as e:
                raise HTTPException(409, str(e)) from e
            except (MissingAtTime, OSError, ValueError, RuntimeError) as e:
                raise HTTPException(422, f"{member.run.path} · {e}") from e
        if not offsets:
            raise HTTPException(422, "No valid member seeds. Check the field and search radius.")
        for member, index in checked:
            check_files(member, index)
        with refresh_lock:
            check_cancelled()
            if not is_open(snapshot) or snapshot.collection is not group or snapshot.alignment is not previous:
                raise HTTPException(409, "Ensemble or tracks changed. Retry tracking.")
            snapshot.alignment = (uuid.uuid4().hex, offsets)
            return dict(id=snapshot.alignment[0], summary=summary)

    def track_offsets(runs, tracks):
        offsets = {}
        for track in tracks:
            if track.path not in runs or track.path in offsets:
                raise HTTPException(422, "Choose one Explore file per selected run")
            try:
                offsets[track.path] = track.offsets(runs[track.path])
            except ValueError as e:
                raise HTTPException(422, f"{track.path} · {e}") from e
        if not offsets:
            raise HTTPException(422, "Select at least one member track")
        return offsets

    @app.post("/api/reference/tracks")
    def align_reference(request: Request, source_id: str, reference_id: str, tracks: list[tracking.MemberTrack]):
        require_local(request, view=True)
        with refresh_lock:
            snapshot = page(source_id, "Select the comparison dataset again")
            other = snapshot.reference
            if other is None or other.info["source"] != reference_id:
                raise HTTPException(409, "Select the comparison dataset again")
            if not compatible(snapshot.run, other.run):  # (the offsets are in cells)
                raise HTTPException(422, "Storm alignment needs matching grids")
            runs = {m.run.path: m.info for m in (snapshot, other)}
            offsets = track_offsets(runs, tracks)
            if offsets.keys() != runs.keys():
                raise HTTPException(422, "Choose an Explore file for each comparison run")
            snapshot.pair_alignment = (uuid.uuid4().hex, offsets)
            return dict(id=snapshot.pair_alignment[0])

    @app.post("/api/ensemble/tracks")
    def align_members(request: Request, source_id: str, ensemble_id: str, tracks: list[tracking.MemberTrack]):
        require_local(request)
        with refresh_lock:
            snapshot = page(source_id, "Select the ensemble again")
            group = snapshot.collection
            if group is None or group[0] != ensemble_id:
                raise HTTPException(409, "Select the ensemble again")
            runs = {m.run.path: m.info for m in [snapshot, *group[1]]}
            offsets = track_offsets(runs, tracks)
            snapshot.alignment = (uuid.uuid4().hex, offsets)
            return dict(id=snapshot.alignment[0])

    @app.post("/api/reference")
    def select_reference(request: Request, source_id: str, folder: str):
        require_local(request, view=True)
        with refresh_lock:
            snapshot = page(source_id, "Refresh the dataset list")
            if folder not in svc.catalog:
                raise HTTPException(409, "Refresh the dataset list")
            try:
                selected = snapshot if folder == snapshot.run.path else open_run(folder)
            except Exception as e:
                raise HTTPException(503, "Could not open reference dataset") from e
            a, b = snapshot.run, selected.run
            same = compatible(a, b)
            if not same and (issue := place_issue(a, b)):
                raise HTTPException(422, issue)
            snapshot.pair_alignment = None
            snapshot.reference = selected
            return selected.info if same or not a.grid else dict(selected.info, interpolated=True)
