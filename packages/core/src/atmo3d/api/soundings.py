"""Pinned columns and box means for the Explore sounding comparison."""
import base64
import io
import threading
import time
from functools import lru_cache
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, FiniteFloat

from ..core import sounding_plot as plot, thermo
from ..core.run import check_cancelled
from ..core.fields import sounding_wind10
from ..theme import POINT_COLORS

_render = threading.Lock()


Bounds = tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]


class Point(BaseModel):
    t: int
    x: FiniteFloat
    y: FiniteFloat
    radius: FiniteFloat = Field(default=0, ge=0)
    box: Bounds | None = None
    motion: tuple[FiniteFloat, FiniteFloat] | None = None


class Comparison(BaseModel):
    render: Literal["full", "layers", "motion"] = "full"
    parcel: Literal["sb", "ml", "mu"] = "ml"
    storm: Literal["rm", "lm", "mean", "domain", "track"] = "rm"
    units: Literal["m/s", "kt"] = "m/s"
    base: bool = False  # (the run's base state behind the soundings)
    skew: Bounds | None = None
    hodo: Bounds | None = None
    source: str
    points: list[Point] = Field(min_length=1, max_length=4)


def volume_names(run):
    names = run.catalog.sounding_names()
    return (*names, "zagl") if run.terrain else names


def has_base(run):
    names = run.catalog.sounding_names(base=True)
    return names is not None and all(run.has(n) for n in names)


def volumes_fit(run, names, ahead=False):
    return run.fits(4 * run.nk * run.nj * run.ni * len(names) * (2 if ahead else 1))


def sampler(run):
    """Keep small point neighborhoods, column means and diagnostics per snapshot."""
    @lru_cache(maxsize=2)
    def tile(t, missing, x, y):
        # CM1 can decompress a full horizontal level even for one point.
        return run.read_boxes(missing, t, x, min(x + 32, run.ni), y, min(y + 32, run.nj))


    def columns(c, names):
        """thermo.analyze's columns from the mean profiles c, with ground-relative winds."""
        th, p, qv, u, v = names[:5]
        return (c.get("zagl", run.z * 1000), c[p], c[th], c[qv], c[u] + run.umove, c[v] + run.vmove)

    @lru_cache(maxsize=16)
    def column(t, box):
        names = volume_names(run)
        i, ii, j, jj = box
        if box == (0, run.ni, 0, run.nj):  # (the whole domain, of any size: averaged a few levels at a time)
            for name in names:
                run.cached_or_loading(name, t)  # (wait for a read under way, not read twice)
            c = run.mean_profiles(names, t)
            return columns(c, names), sounding_wind10(run, t)
        if (ii - i) * (jj - j) * run.nk * len(names) > 16_000_000:
            raise ValueError("This area is too large to average. Choose a smaller one, or Live domain mean")
        # Explore preloads the active time. Historical pins should only read their boxes.
        fields = {}
        for name in names:
            volume = run.cached_or_loading(name, t)
            if volume is not None:
                fields[name] = volume[:, j:jj, i:ii]
        missing = [name for name in names if name not in fields]
        if missing and ii == i + 1 and jj == j + 1 and run.nk * len(missing) <= 2048:
            x, y = i // 32 * 32, j // 32 * 32
            for name, a in tile(t, tuple(missing), x, y).items():
                fields[name] = a[:, j-y:j-y+1, i-x:i-x+1]
        elif missing:
            fields.update(run.read_boxes(missing, t, *box))
        c = {n: a.mean(axis=(1, 2), dtype=np.float64) for n, a in fields.items()}
        return columns(c, names), sounding_wind10(run, t, box)

    @lru_cache(maxsize=32)
    def analyze(t, box, storm, motion):
        values, wind10 = column(t, box)
        domain = (run.umove, run.vmove)
        rot = run.earth_rotation(box)  # (grid-relative winds: show them earth-relative)
        if rot is not None:
            values = (*values[:4], *thermo.earth(*values[4:], rot))
            wind10 = wind10 and thermo.earth(*wind10, rot)
            domain = thermo.earth(*domain, rot)
            motion = motion and thermo.earth(*motion, rot)
        result = thermo.analyze(*values, domain=domain,
                                storm="custom" if storm == "track" else storm,
                                custom=motion or (0., 0.), kappa=run.catalog.kappa, wind10=wind10)
        result["domain"] = domain
        return result

    @lru_cache(maxsize=1)
    def base_columns():
        names = run.catalog.sounding_names(base=True)
        got = run.mean_profiles(names + (("zagl",) if run.terrain else ()), 0)
        return [got[n] for n in names], got.get("zagl", run.z * 1000), sounding_wind10(run, 0)

    @lru_cache(maxsize=8)
    def base(box, storm, motion):
        """The base state (its domain mean at the first output), its winds turned to
        earth-relative as the sounding over box is."""
        (th, p, qv, u, v), z, wind10 = base_columns()
        u, v, domain = u + run.umove, v + run.vmove, (run.umove, run.vmove)
        rot = run.earth_rotation(box)
        if rot is not None:
            u, v = thermo.earth(u, v, rot)
            wind10 = wind10 and thermo.earth(*wind10, rot)
            domain = thermo.earth(*domain, rot)
            motion = motion and thermo.earth(*motion, rot)
        return thermo.analyze(z, p, th, qv, u, v, domain=domain,
                              storm="custom" if storm == "track" else storm,
                              custom=motion or (0., 0.), kappa=run.catalog.kappa, wind10=wind10)

    analyze.base = base
    return analyze


def profile(run, point, storm, analyze):
    if storm == "track" and point.motion is None:
        raise ValueError("Tracked motion unavailable at this sounding time")

    def span(axis, x, offset):
        if not axis[0] <= x <= axis[-1]:
            raise ValueError("Pick a point inside the grid")
        lo, hi = x - point.radius, x + point.radius
        if point.box is not None:
            lo, hi = point.box[offset:offset + 2]
            if not axis[0] <= lo <= x <= hi <= axis[-1] or lo == hi:
                raise ValueError("Invalid sounding box")
        first = int(np.searchsorted(axis, lo))
        stop = int(np.searchsorted(axis, hi, side="right"))
        if first == stop:
            first = int(np.argmin(abs(axis - x)))
            stop = first + 1
        return first, stop

    i, ii = span(run.xh, point.x, 0)
    j, jj = span(run.yh, point.y, 2)
    box = i, ii, j, jj
    result = analyze(point.t, box, storm, point.motion if storm == "track" else None)
    return result, f"{ii-i}×{jj-j}", box


def compare(run, request, analyze):
    for key in ("skew", "hodo"):
        bounds = getattr(request, key)
        if bounds is None:
            continue
        a, b, c, d = bounds
        vertical = 1 <= d < c <= 1200 if key == "skew" else -1000 <= c < d <= 1000
        if not (-1000 <= a < b <= 1000 and vertical and b-a >= .01 and abs(d-c) >= .01):
            raise ValueError("Invalid plot limits or selection too small")
    if request.base and not has_base(run):
        raise ValueError("This run has no base state")
    start = time.perf_counter()
    items, sizes, base = [], [], None
    for n, point in enumerate(request.points):
        check_cancelled()
        result, size, box = profile(run, point, request.storm, analyze)
        if request.base and not n:  # (turned as the first sounding's winds)
            base = analyze.base(box, request.storm, point.motion if request.storm == "track" else None)
        sizes.append(size)
        items.append((str(n + 1), POINT_COLORS[n], result))
    sampled = time.perf_counter()
    payload = {}
    if request.render != "motion":
        payload.update(render_chart(items, request, base))
    if request.render == "layers":
        payload["timing"] = dict(profiles=round(1000 * (sampled - start)),
                                 chart=round(1000 * (time.perf_counter() - sampled)))
    if request.render != "full":
        wf = plot._wfac(request.units)
        def vector(pair):
            return [float(v * wf) for v in pair] if np.isfinite(pair).all() else None
        first = items[0][2]["prof"]
        payload.update(motions=[vector(r["kin"]["storm"]) for _, _, r in items],
                       surface=vector((first["u"][0], first["v"][0])))
    rows, pressure = [], {}
    for group in zip(*(plot.param_rows(r, request.units)
                        for r in [r for _, _, r in items] + ([base] if base else []))):
        name, _, unit, *_ = group[0]
        values = [plot._cell(row[1], row[3] if len(row) > 3 else "{:.0f}", unit)
                  for row in group] if unit is not None else []
        if len(group[0]) > 4:
            pressure[name] = [plot._cell(value, fmt, alt_unit)
                              for *_, (value, alt_unit, fmt) in group] + [group[0][4][1]]
        rows.append([name, *values, unit or ""])
    return dict(rows=rows, pressure=pressure, sizes=sizes, **payload)


def render_chart(items, request, base=None):
    check_cancelled()
    with _render:
        check_cancelled()
        fig = plot.skewt_hodo_figure(items, base, parcel=request.parcel, units=request.units,
                                     interactive=request.render == "layers",
                                     limits=dict(skew=request.skew, hodo=request.hodo))
        for ax in fig.cv_axes.values():
            if ax.get_legend():
                ax.get_legend().get_frame().set_facecolor("#0f1b2d")
        buf = io.BytesIO()
        fig.savefig(buf, format="svg", transparent=True)
        axes = {key: dict(frame=plot._frame(fig, ax), transform=plot._affine(fig, ax, key == "skew"))
                for key, ax in fig.cv_axes.items()}
    return dict(image="data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode(),
                axes=axes)
