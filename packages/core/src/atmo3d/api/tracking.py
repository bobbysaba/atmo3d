"""Stateless storm edits. Each browser owns its fixes and undo history."""
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, FiniteFloat

from ..core import track


class Fix(BaseModel):
    x: FiniteFloat
    y: FiniteFloat
    source: Literal["manual", "auto", "loaded"] = "manual"


class Search(BaseModel):
    source: str
    t: int
    start: int = 0
    end: int = 0
    metric: str = "w"
    field: str | None = None
    sense: Literal["min", "max"] = "max"
    zkm: FiniteFloat = Field(default=3, ge=0)
    radius: FiniteFloat = Field(default=10, gt=0, le=10000)
    smooth: FiniteFloat = Field(default=0, ge=0, le=100)
    stop: FiniteFloat | None = None
    nearest: bool = True
    kernel: Literal["box", "gauss"] = "box"
    fix: Literal["peak", "centroid"] = "peak"
    cutoff: FiniteFloat = Field(default=50, ge=1, le=99)
    whole: bool = False

    def options(self, info, start, end, snap):
        if self.metric not in info["track_metrics"].values():
            raise ValueError("Unavailable tracking metric")
        opts = dict(metric=self.metric, zkm=self.zkm, radius=self.radius,
                    smooth=self.smooth, stop=self.stop, nearest=self.nearest,
                    kernel=self.kernel, fix=self.fix, cutoff=self.cutoff, whole=self.whole,
                    t_from=start, t_to=end, snap=snap)
        if self.metric == "field":
            if not any(f["name"] == self.field for f in info["fields"]):
                raise ValueError("Unavailable tracking field")
            opts.update(field=self.field, sense=self.sense)
        return opts


class MemberSeed(Search):
    ensemble_id: str
    point: Fix
    events: list[int] | None = None

    def interval(self, primary, member, seed):
        # Use the same elapsed window, including intermediate member outputs.
        delta = np.asarray(member.times, dtype=float) - member.times[seed]
        left = primary.times[self.start] - primary.times[self.t]
        right = primary.times[self.end] - primary.times[self.t]
        indices = np.flatnonzero((delta >= left - 1) & (delta <= right + 1))
        return int(indices[0]), int(indices[-1])


class Edit(Search):
    snap: bool = False
    fixes: dict[int, Fix]
    action: Literal["place", "delete", "track", "import", "csv", "txt", "smooth"]
    text: str = Field(default="", max_length=4_000_000)
    storm: str | None = None
    point: Fix | None = None

    def apply(self, snapshot, check):
        run, info = snapshot.run, snapshot.info
        if info.get("track_metrics") is None:  # ({}: by hand only)
            raise ValueError("Tracking unavailable")
        a, b, c, d = info["extent"]
        fixes = {t: p.model_dump() for t, p in self.fixes.items()}
        if self.action == "import":
            fixes = track.load_text(run, self.text, self.storm)
            for p in fixes.values():
                if p["source"] not in ("manual", "auto"):
                    p["source"] = "loaded"
        elif self.action == "place":
            if not self.point:
                raise ValueError("Select a position")
            fixes[self.t] = dict(x=self.point.x, y=self.point.y, source="manual")
        elif self.action == "delete":
            fixes.pop(self.t, None)
        for t, p in fixes.items():
            if not (0 <= t < len(run.times) and a <= p["x"] <= b and c <= p["y"] <= d):
                raise ValueError("Fix outside run")
        check(snapshot, self.t)
        if self.action == "track":
            if self.t not in fixes or not 0 <= self.start <= self.t <= self.end < len(run.times):
                raise ValueError("Place a fix inside the requested interval")
            opts = self.options(info, self.start, self.end, snap=self.snap)
            seed = fixes[self.t]
            interval = range(self.start, self.end + 1)
            for t in interval:
                check(snapshot, t)
            result = track.track(run, self.t, seed["x"], seed["y"], opts,
                                 fields=snapshot.fields)
            for t in interval:
                check(snapshot, t)
            if not result:
                raise ValueError("No valid field at seed")
            for t in interval:
                fixes.pop(t, None)
            fixes.update(result)
            if not self.snap:
                fixes[self.t] = seed

        # A missing output breaks coverage. Never infer motion across the gap.
        times = sorted(fixes)
        for segment in np.split(times, np.flatnonzero(np.diff(times) != 1) + 1):
            group = {int(t): fixes[t] for t in segment}
            if self.action == "smooth":
                # Halfway toward the time-interpolated neighbors preserves uniform motion.
                seconds = np.asarray(run.times, float)[segment.astype(int)]
                if np.any(np.diff(seconds) <= 0):
                    raise ValueError("Smoothing requires increasing output times")
                for axis in ("x", "y"):
                    values = np.array([p[axis] for p in group.values()])
                    for i, t in enumerate(segment[1:-1], 1):
                        w = (seconds[i] - seconds[i-1]) / (seconds[i+1] - seconds[i-1])
                        fixes[t][axis] = (values[i] + (1-w)*values[i-1] + w*values[i+1]) / 2
                        fixes[t]["source"] = "auto"
            for t, uv in track.motion(run, group).items():
                if np.isfinite(uv).all():
                    fixes[t]["motion"] = uv
        if self.action in ("csv", "txt"):
            sep = "," if self.action == "csv" else " "
            lines = [sep.join("time_index time_s x_km y_km x_ground_km y_ground_km "
                              "u_motion_ms v_motion_ms source".split())]
            for t in times:
                p = fixes[t]
                seconds = float(run.times[t])
                row = (t, seconds, p["x"], p["y"], p["x"] + run.umove * seconds / 1000,
                       p["y"] + run.vmove * seconds / 1000, *p.get("motion", ("nan", "nan")),
                       p["source"])
                lines.append(sep.join(map(str, row)))
            return {"text": "\n".join(lines) + "\n"}
        return {t: {k: p[k] for k in ("x", "y", "source", "motion") if k in p}
                for t, p in fixes.items()}


def component(values, seed, threshold, xf, yf, zf=None):
    """Face-connected cells at or above threshold, without a search window."""
    from scipy.ndimage import label

    labels, _ = label(np.isfinite(values) & (values >= threshold))
    target = labels[seed]
    if not target:
        raise ValueError("The fix is below threshold or missing at this level")
    indices = np.nonzero(labels == target)
    j, i = indices[-2:]
    area = np.diff(xf)[i] * np.diff(yf)[j]
    result = dict(cells=len(i), peak=float(values[indices].max()))
    if zf is None:
        return dict(result, area=float(area.sum()))
    k = indices[0]
    bottom, top = zf[k, j, i], zf[k + 1, j, i]
    if not np.all(np.isfinite(top - bottom) & (top > bottom)):
        raise ValueError("Invalid vertical cell boundaries")
    return dict(result, volume=float(area @ (top - bottom)),
                base=float(bottom.min()), top=float(top.max()))


class Updraft(BaseModel):
    source: str
    t: int
    point: Fix
    level: int = Field(ge=0)
    threshold: FiniteFloat
    volume: bool

    def measure(self, snapshot):
        from .maps import faces

        run = snapshot.run
        a, b, c, d = snapshot.info["extent"]
        if "w" not in (snapshot.info.get("track_metrics") or {}).values() or self.level >= run.nk:
            raise ValueError("Unavailable updraft level or grid")
        if not (a <= self.point.x <= b and c <= self.point.y <= d):
            raise ValueError("Fix outside run")
        i, j = run.ij(self.point.x, self.point.y)
        xf = faces(run.xh, getattr(run, "xf", None))
        yf = faces(run.yh, getattr(run, "yf", None))
        w = snapshot.fields.role("w")
        if self.volume:
            return component(snapshot.fields.volume(w, self.t), (self.level, j, i),
                             self.threshold, xf, yf, run.heights(self.t, w=True))
        plane = snapshot.fields.plane(w, self.t, "level", self.level)
        return component(plane, (j, i), self.threshold, xf, yf)


class MemberTrack(BaseModel):
    path: str
    model: str
    times: list[FiniteFloat]
    fixes: dict[int, Fix]

    def offsets(self, info):
        """Source cell offsets relative to the center of the composite grid."""
        if self.model != info["model"] or self.times != info["times"][:len(self.times)]:
            raise ValueError("Track model or output times differ from the selected run")
        if not self.fixes or not info["uniform_grid"]:
            raise ValueError("Select a nonempty track on a uniform grid")
        x, y = info["xh"], info["yh"]
        offsets = {}
        for t, fix in self.fixes.items():
            if not (0 <= t < len(self.times) and x[0] <= fix.x <= x[-1] and y[0] <= fix.y <= y[-1]):
                raise ValueError("Track fix outside the saved run")
            offsets[t] = (int(np.argmin(np.abs(np.asarray(x) - fix.x))) - len(x) // 2,
                          int(np.argmin(np.abs(np.asarray(y) - fix.y))) - len(y) // 2)
        return offsets
