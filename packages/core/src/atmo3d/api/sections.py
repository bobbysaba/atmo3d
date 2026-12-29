"""Cross sections: the transect's own field plus further layers
(fills drawn over it, contours, in-plane vectors), vertical limits, its own range and
a difference against another output of this run or the comparison run."""
import math
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, FiniteFloat

from ..core import logscale, render, vectors
from ..core.fields import palette
from ..core.run import carry, check_cancelled, reporting
from ..core.render import contour_lines, parse_levels
from .masks import OPS

Palette = Literal["viridis", "plasma", "inferno", "magma", "cividis", "turbo", "RdBu_r", "BrBG", "reflectivity"]
HEIGHTS = 375  # samples up the section


def _lines(lines):
    """contour_lines' rows as one NaN-separated (2, n) array (x row, y row)."""
    if not lines["xs"]:
        return np.zeros((2, 0), np.float32)
    nan = np.array([np.nan])
    xs = np.concatenate([np.concatenate((x, nan)) for x in lines["xs"]])[:-1]
    ys = np.concatenate([np.concatenate((y, nan)) for y in lines["ys"]])[:-1]
    return np.vstack([xs, ys]).astype(np.float32)


def marks(lines):
    """[[first point index in _lines' array, level], ...]: each row's level, for labels."""
    out, start = [], 0
    for x, lv in zip(lines["xs"], lines["levels"]):
        out.append([start, lv])
        start += len(x) + 1
    return out


def section_points(run, line):
    """(distance, fi, fj) of a section's points; x, y km in place of the grid indices fi, fj
    on a run with no grid, which places its own (core.render.section_coords)."""
    xa, ya, xb, yb = line
    length = math.hypot(xb - xa, yb - ya)
    if not math.isfinite(length) or length <= 0:
        raise ValueError("Choose two different points")
    if not run.grid:
        x0, x1, y0, y1 = run.extent
        if not (x0 <= min(xa, xb) and max(xa, xb) <= x1 and y0 <= min(ya, yb) and max(ya, yb) <= y1):
            raise ValueError("Select endpoints inside the data's area")
        return render.section_coords(run, (xa, ya), (xb, yb))[:3]
    for axis, a, b in ((run.xh, xa, xb), (run.yh, ya, yb)):
        if not axis[0] <= min(a, b) <= max(a, b) <= axis[-1]:
            raise ValueError("Select endpoints inside the model grid")
    # Sample in physical distance, then locate each point between native centres.
    spacing = min(np.diff(run.xh).min(), np.diff(run.yh).min())
    distance = np.linspace(0, length, min(1200, math.ceil(length / spacing) + 1))
    x = xa + (xb - xa) * (distance / length)
    y = ya + (yb - ya) * (distance / length)
    return distance, np.interp(x, run.xh, np.arange(run.ni)), np.interp(y, run.yh, np.arange(run.nj))


class SectionMask(BaseModel):
    """Show the section field only where another 3D field, sampled on the same transect at each
    height, passes a threshold (as api/masks.py on a map fill, with no level of its own)."""
    field: str
    op: Literal[">", ">=", "<", "<="]
    value: FiniteFloat


class SectionFill(BaseModel):
    field: str
    opacity: FiniteFloat = Field(0.6, ge=0, le=1)
    cmap: Palette | None = None
    log: bool = False
    mask: SectionMask | None = None  # (its own, as a map fill overlay's)


class SectionContour(BaseModel):
    field: str
    levels: str = Field("auto", max_length=200)
    color: str = Field("#000000", pattern=r"^#[0-9a-fA-F]{6}$")


class SectionVectors(BaseModel):
    vector: str = "wind"
    frame: str = "ground"
    across: int = Field(28, ge=4, le=80)
    ref: FiniteFloat | None = Field(None, gt=0)


class Minus(BaseModel):
    """Subtract the same field at output t of this run, or of the comparison run
    (`source`; t None: its output matching this time)."""
    source: str | None = None
    t: int | None = None


class SectionStyle(BaseModel):
    bottom: FiniteFloat | None = None
    top: FiniteFloat | None = None
    low: FiniteFloat | None = None
    high: FiniteFloat | None = None
    cmap: Palette | None = None
    log: bool = False
    fills: list[SectionFill] = Field(default_factory=list, max_length=3)
    contours: list[SectionContour] = Field(default_factory=list, max_length=3)
    vectors: SectionVectors | None = None
    minus: Minus | None = None
    mask: SectionMask | None = None

    def check(self, F, frames):
        """ValueError naming what the run cannot draw."""
        if (self.low is None) != (self.high is None) or (self.low is not None and not self.low < self.high):
            raise ValueError("Choose both section bounds, minimum below maximum")
        if self.bottom is not None and self.top is not None and not self.bottom < self.top:
            raise ValueError("Section bottom must be below its top")
        for layer in [*self.fills, *self.contours]:
            if layer.field not in F or F[layer.field].ndim != 3:
                raise ValueError(f"Section layer {layer.field!r} is not an available three-dimensional field")
        for m in [self.mask, *(f.mask for f in self.fills)]:
            if m and (m.field not in F or F[m.field].ndim != 3):
                raise ValueError(f"Section mask field {m.field!r} is not an available three-dimensional field")
        if self.vectors:
            if self.vectors.vector not in vectors.options(F).values():
                raise ValueError(f"This run has no {self.vectors.vector!r} vector fields")
            if vectors.VECTORS[self.vectors.vector].framed and self.vectors.frame not in frames:
                raise ValueError("Unavailable section wind frame. Storm-relative needs a tracked storm motion.")

    def names(self, F, name):
        """(the 3D fields drawn, the native fields they read)."""
        shown = [name, *(f.field for f in self.fills), *(c.field for c in self.contours),
                 *(m.field for m in [self.mask, *(f.mask for f in self.fills)] if m)]
        if self.vectors:
            shown += vectors.fields(F, self.vectors.vector)
        if F.run.terrain:
            shown.append("zmsl")
        native = [n for s in shown if s in F for n in F.native_deps(s)]
        return list(dict.fromkeys(shown)), list(dict.fromkeys(native))


def compute(run, F, t, line, name, style=None, motion=None, minus=None, cancelled=None, tick=None):
    """(head, arrays) of a section.  minus: (fields, t) to subtract, or None."""
    style = style or SectionStyle()
    distance, fi, fj = section_points(run, line)
    default = min(15., float(run.z[-1] if run.grid else run.ztop))
    bottom, top, _ = render.section_span(run, fi, fj, style.top if style.top is not None else default)
    if style.bottom is not None:
        bottom = max(bottom, style.bottom)
    if not bottom < top:
        raise ValueError("Section vertical limits leave no height range")
    heights = np.linspace(bottom, top, HEIGHTS)
    shown, native = style.names(F, name)
    whole = F.fits(shown, t)
    # The inputs are read side by side in the reader pool, then sampled.
    if whole and cancelled is not None and not run.load_volumes(native, t, progress=tick, cancelled=cancelled):
        return None
    other = None
    if minus is not None:
        F2, t2 = minus
        if name not in F2 or F2[name].units != F[name].units or F2[name].ndim != 3:
            raise ValueError(f"{F[name].label} is missing or incompatible in {F2.run.name}")
        r2 = F2.run
        if F2.fits([name], t2) and cancelled is not None and \
                not r2.load_volumes(F2.native_deps(name), t2, progress=tick, cancelled=cancelled):
            return None
        other = F2, t2

    def sample(field):
        return render.section_field(F, field, t, fi, fj, heights, F.tracked(field, motion), whole)

    def subtract(values):
        F2, t2 = other
        if F2 is F:
            return values - render.section_field(F, name, t2, fi, fj, heights, F.tracked(name, motion), whole)
        try:
            d2, i2, j2 = section_points(F2.run, line)
        except ValueError as e:
            raise ValueError(f"The transect leaves the grid of {F2.run.name}") from e
        b = render.section_field(F2, name, t2, i2, j2, heights, F2.tracked(name, motion), F2.fits([name], t2))
        if d2.size != distance.size:
            b = render.regrid(b, d2, heights, distance, heights)
        return values - b

    def masked(values, m):
        mv = sample(m.field)
        with np.errstate(invalid="ignore"):
            return np.where(OPS[m.op](mv, m.value) & np.isfinite(mv), values, np.nan)

    def described(m):
        md = F[m.field]
        return dict(field=m.field, label=md.label, units=md.units, op=m.op, value=m.value)

    def fill(layer):
        values = sample(layer.field)
        lo, hi, linthresh = logscale.auto_range(values) if layer.log else (*F.auto_range(layer.field, values), None)
        d = F[layer.field]
        head = dict(field=layer.field, label=d.label, units=d.units, opacity=layer.opacity,
                    lo=_finite(lo), hi=_finite(hi), palette=palette(layer.cmap or d.cmap, 256, False, *logscale.palette_ends(lo, hi, linthresh)))
        if layer.log:
            head["log"] = linthresh
        if layer.mask:  # (after the range, as the section field's)
            values = masked(values, layer.mask)
            head["mask"] = described(layer.mask)
        return values, head

    def contour(layer):
        values = sample(layer.field)
        lv = parse_levels(layer.levels, *F.auto_range(layer.field, values))
        d = F[layer.field]
        pos = contour_lines(distance, heights, values, lv[lv >= 0])
        neg = contour_lines(distance, heights, values, lv[lv < 0])
        return (_lines(pos), _lines(neg),
                dict(field=layer.field, label=d.label, units=d.units, color=layer.color,
                     levels=[float(v) for v in lv], marks=dict(pos=marks(pos), neg=marks(neg))))

    def arrows(o):
        c = vectors.comps(F, o.vector)
        u, v = sample(c[0]), sample(c[1])
        w = sample(c[2]) if c[2] else np.zeros_like(u)
        d = vectors.VECTORS[o.vector]
        if d.framed:
            u, v = vectors.to_frame(run, u, v, o.frame, motion)
        xa, ya, xb, yb = line
        length = math.hypot(xb - xa, yb - ya)
        along = (u * (xb - xa) + v * (yb - ya)) / length
        si = max(1, distance.size // o.across)
        zi = max(1, int(round(heights.size / max(o.across * 0.45, 1))))
        cols, rows = slice(si // 2, None, si), slice(zi // 2, None, zi)
        return (distance[cols], heights[rows], along[rows, cols], w[rows, cols],
                dict(label=vectors.label(o.vector, o.frame if d.framed else None), units=d.units,
                     ref=float(o.ref or d.ref)))

    # The layers are independent: sampling (scipy) and contouring (contourpy) release
    # the GIL, so up to four run beside the first fill.
    work = [(fill, f) for f in style.fills] + [(contour, c) for c in style.contours] + \
           ([(arrows, style.vectors)] if style.vectors else [])

    @carry
    def layer(fn, options):
        with reporting(cancelled=cancelled):
            check_cancelled()
            return fn(options)

    with ThreadPoolExecutor(min(4, max(1, len(work)))) as pool:
        jobs = [pool.submit(layer, f, o) for f, o in work]
        check_cancelled()
        values = sample(name)
        if other is not None:
            values = subtract(values)
        results = [j.result() for j in jobs]

    d = F[name]
    if style.low is not None:
        lo, hi = style.low, style.high
    else:
        lo, hi = render.diff_range(values) if other is not None else F.auto_range(name, values)
    linthresh = None
    if style.log:
        lo, hi, linthresh = logscale.auto_range(values) if style.low is None else logscale.set_range(lo, hi)
    if style.mask:  # (after the range, so turning the mask on or off keeps the colours)
        values = masked(values, style.mask)
    cmap = style.cmap or ("RdBu_r" if other is not None else d.cmap)
    head = dict(lo=_finite(lo), hi=_finite(hi), terrain=bool(run.terrain), field=name, label=d.label,
                units=d.units, palette=palette(cmap, 256, False, *logscale.palette_ends(lo, hi, linthresh)), bottom=float(bottom), top=float(top),
                fills=[], contours=[], cmap=cmap)
    if not run.grid:
        head["note"] = run.view_note()  # (how values between the samples come about)
    if style.log:
        head["log"] = linthresh
    if style.mask:
        head["mask"] = described(style.mask)
    arrays = [("distance", distance.astype(np.float32)), ("heights", heights.astype(np.float32)),
              ("section", np.asarray(values, np.float32))]
    if other is not None:
        F2, t2 = other
        head["difference"] = (f"minus {F2.run.time_label(t2)}" if F2 is F
                              else f"minus {F2.run.name} · {F2.run.time_label(t2)}")
    for (f, _), result in zip(work, results):
        if f is fill:
            arrays.append((f"section:fill{len(head['fills'])}", np.asarray(result[0], np.float32)))
            head["fills"].append(result[1])
        elif f is contour:
            i = len(head["contours"])
            arrays += [(f"section:contour{i}:pos", result[0]), (f"section:contour{i}:neg", result[1])]
            head["contours"].append(result[2])
        else:
            s, z, a, w, meta = result
            arrays += [("vec:s", s.astype(np.float32)), ("vec:z", z.astype(np.float32)),
                       ("vec:u", np.asarray(a, np.float32)), ("vec:w", np.asarray(w, np.float32))]
            head["vectors"] = meta
    return head, arrays


def _finite(x):
    return None if x is None or not np.isfinite(x) else float(x)
