"""3D streamline settings, and whether a grid's horizontal spacing is uniform."""
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, FiniteFloat


class Seeds(BaseModel):
    frame: Literal["ground", "grid", "storm"]
    n: int = Field(ge=2, le=24)
    z: FiniteFloat = Field(ge=0, le=40)
    top: FiniteFloat = Field(15, gt=0, le=40)  # km: the 3D view's top
    box: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat] | None = None

    def check(self, info):
        if not info["streamlines"] or self.frame not in info["wind_frames"]:
            raise ValueError("Unavailable 3D wind frame or grid")
        if self.z > self.top:
            raise ValueError("The streamlines' seeds are above the 3D view's top")
        if self.box:
            a, b, c, d = self.box
            x0, x1, y0, y1 = info["extent"]
            if not (x0 <= a < b <= x1 and y0 <= c < d <= y1):
                raise ValueError("Choose two opposite corners inside the domain")


def uniform(run):
    if not run.grid or min(run.ni, run.nj, run.nk) < 2:
        return False
    return all(
        np.allclose(np.diff(axis), step / 1000, rtol=1e-4, atol=1e-6)
        for axis, step in ((run.xh, run.dx), (run.yh, run.dy)))


def _lines(run, fields, t, box, heights, seeds, motion):
    from ..core.volume3d import frame_offset, streamlines

    u, v, w = (fields.volume(n, t) for n in run.catalog.names(("u", "v", "w")))
    return streamlines(run, u, v, w, box, seeds.top, seeds.z, seeds.n, direction="both",
                       offset=frame_offset(run, seeds.frame, motion), seed_box=seeds.box, H=heights)


def trace(run, fields, t, box, heights, seeds, motion=None, *, head=None):
    result = _lines(run, fields, t, box, heights, seeds, motion)
    if not result:
        return 0, []
    if head is not None:
        start, end, _ = result["segs"].T
        head["stream_edges"] = (end - start - 1).tolist()
        head["stream_vorticity"] = all(fields.role(r) for r in ("xvort", "yvort", "zvort"))
    xyz = np.column_stack([result[k] for k in "xyz"])
    valid = np.isfinite(xyz).all(axis=1)
    edges = np.flatnonzero(valid[:-1] & valid[1:])
    return result["n"], [("flow", xyz[np.column_stack((edges, edges + 1))]),
                         ("seeds", xyz[result["segs"][:, 2]])]


class Sample(BaseModel, extra="forbid"):
    source: str
    t: int = Field(ge=0)
    stream: Seeds
    scene_box: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat] | None = None
    motion: tuple[FiniteFloat, FiniteFloat] | None = None
    seeds: list[tuple[FiniteFloat, FiniteFloat, FiniteFloat]] = Field(min_length=1, max_length=5)
    field: str = "_speed"

    def sample(self, snapshot):
        from ..core import volume3d

        run, fields, info = snapshot.run, snapshot.fields, snapshot.info
        frames = info["wind_frames"]
        if self.motion is not None:
            if not info["storm_winds"]:
                raise ValueError("Unavailable tracked storm motion")
            frames = [*frames, "storm"]
        self.stream.check(dict(info, wind_frames=frames))
        box = self.scene_box or info["extent"]
        a, b, c, d = box
        x0, x1, y0, y1 = info["extent"]
        if not (x0 <= a < b <= x1 and y0 <= c < d <= y1):
            raise ValueError("Invalid 3D area")
        i, j = run.ij(a, c)
        k, l = run.ij(b, d)
        if i == k or j == l:
            raise ValueError("Select at least two grid points on each axis")
        name = self.field
        wind = fields.cat.names(("u", "v", "w"))
        vort = fields.cat.names(("xvort", "yvort", "zvort")) if name == "_ws" else ()
        if not all(n and n in fields for n in vort):
            raise ValueError("Streamwise vorticity needs all three vorticity components")
        native = name in ("_speed", "_ws")
        if not native and (name not in fields or fields[name].ndim != 3):
            raise ValueError("Choose an available 3D field")
        heights = run.heights(self.t, "msl") if run.terrain else None
        lines = _lines(run, fields, self.t, box, heights, self.stream, self.motion)
        if not lines:
            return [None] * len(self.seeds)
        xyz = np.column_stack([lines[key] for key in "xyz"]).astype(float)
        origins = xyz[lines["segs"][:, 2]]
        cu, cv = volume3d.frame_offset(run, self.stream.frame, self.motion)
        parts = not fields.fits(wind + vort if native else [name], self.t)
        out = []
        for seed in self.seeds:
            error = np.max(np.abs(origins - seed), axis=1)
            index = int(error.argmin())
            if error[index] >= 1e-3:  # (seeds are matched within one metre)
                out.append(None)
                continue
            start, end, origin = lines["segs"][index]
            points = xyz[start:end]
            distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
            distance -= distance[origin - start]
            if parts:
                fk, fj, fi = volume3d.point_index(run, self.t, *points.T, parts=True)

            def interpolate(volume):
                return volume3d.sample_points(run, volume, *points.T, t=self.t, H=heights)

            def sample_field(key):
                if parts:
                    return fields.at_levels(key, self.t, fi, fj, fk, storm=self.motion)
                return fields.at_points(key, self.t, interpolate, storm=self.motion)

            def component(key):
                # Use native units for the vector projection, even for scaled display fields.
                if not parts and not fields[key].derived:
                    return interpolate(run.volume(key, self.t))
                return sample_field(key) / np.float32(fields[key].scale)

            if native:
                u, v, w = (component(key) for key in wind)
                u, v = u - cu, v - cv
                values = np.sqrt(u*u + v*v + w*w)
                if vort:
                    ox, oy, oz = (component(key) for key in vort)
                    values = (ox*u + oy*v + oz*w) / np.maximum(values, 1e-6)
            else:
                values = sample_field(name)
            out.append(dict(index=index, points=points.tolist(), distance=distance.tolist(),
                            values=[float(v) if np.isfinite(v) else None for v in values]))
        return out


def register(app, regional_run, check_output):
    from fastapi import HTTPException, Request

    from ..core.run import FileBusy, MissingAtTime

    @app.post("/api/streamline")
    def streamline(request: Request, query: Sample):
        snapshot = regional_run(request, query)
        check_output(snapshot, query.t)
        try:
            profiles = query.sample(snapshot)
        except FileBusy as e:
            raise HTTPException(409, str(e)) from e
        except (MissingAtTime, OSError, ValueError, RuntimeError) as e:
            raise HTTPException(422, str(e)) from e
        check_output(snapshot, query.t)
        return profiles
