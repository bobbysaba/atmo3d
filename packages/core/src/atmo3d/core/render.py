"""Pure computations behind the map and cross-section views.

All functions here are called from worker threads and return numpy arrays, or plain dicts
of them.
"""

import math

import numpy as np
import contourpy
from scipy.ndimage import map_coordinates

from .fields import finite_sample


# ------------------------------------------------------------ helpers
def parse_levels(text, lo, hi, n=8):
    """'5, 10, 20' -> array; 'auto' / '' -> n nice levels in (lo, hi);
    'a:b:c' -> arange(a, b + c/2, c)."""
    text = (text or "").strip().lower()
    if text in ("", "auto"):
        lv = np.linspace(lo, hi, n + 2)[1:-1]
        return lv[lv != 0] if lo < 0 < hi else lv
    if text.count(":") == 2:
        a, b, c = (float(x) for x in text.split(":"))
        return np.arange(a, b + c * 0.5, c)
    return np.array(sorted(float(x) for x in text.replace(";", ",").split(",") if x.strip()))


def _masked(a):
    return np.ma.masked_invalid(a) if not np.isfinite(a).all() else a


def contour_lines(x, y, a, levels):
    """{'xs': [...], 'ys': [...], 'levels': [...]} - one NaN-separated row per level drawn."""
    xs, ys, kept = [], [], []
    if a.size == 0 or len(levels) == 0:
        return dict(xs=xs, ys=ys, levels=kept)
    gen = contourpy.contour_generator(x, y, _masked(a), line_type="Separate")
    for lv in levels:
        segs = gen.lines(lv)
        if not segs:
            continue
        nan = np.array([[np.nan, np.nan]])
        cat = np.concatenate([np.concatenate((s, nan)) for s in segs])[:-1]
        xs.append(cat[:, 0])
        ys.append(cat[:, 1])
        kept.append(float(lv))
    return dict(xs=xs, ys=ys, levels=kept)


# ------------------------------------------------------------ differences
def same_grid(u, v):
    u, v = np.asarray(u, dtype=float), np.asarray(v, dtype=float)
    return u.shape == v.shape and np.allclose(u, v, atol=1e-6)


def regrid(a, x, y, xn, yn):
    """2-D array a on the rectilinear grid (y, x) interpolated bilinearly onto (yn, xn)
    (NaN outside a's grid)."""
    a, x, y = np.asarray(a, dtype=float), np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    rows = np.array([np.interp(xn, x, r, left=np.nan, right=np.nan) for r in a])
    return np.array([np.interp(yn, y, c, left=np.nan, right=np.nan) for c in rows.T]).T


def diff_range(a):
    """Auto range of a difference: symmetric about 0 (99.5th percentile of |a|)."""
    sub = finite_sample(a)
    if sub.size == 0:
        return (-1.0, 1.0)
    m = float(np.percentile(np.abs(sub), 99.5)) or 1.0
    return (-m, m)


def _other_has(F, F2, name):
    if name not in F2:
        raise ValueError(f"difference: {F[name].label} is not in {F2.run.name}")


def same_levels(r, r2):
    """Whether a model level's number means the same height in both runs."""
    z, z2 = getattr(r, "z", None), getattr(r2, "z", None)
    return r2 is r or z is None or z2 is None or same_grid(z, z2)


def same_place(r, r2):
    """Whether the values of two runs lie at the same x, y and z: the same cells, or (with
    no grid) the map's own pixels, which a reader gives for either run."""
    return r2 is r or not (r.grid or r2.grid) or (same_grid(r.xh, r2.xh) and same_grid(r.yh, r2.yh) and same_levels(r, r2))


def minus_plane(F, F2, name, t2, mode, level, fstorm=None):
    """Field `name` of the run of F2 at time index t2, on the grid of F's run (what a
    map difference subtracts): as is on the same grid, else interpolated (NaN outside
    the other run's domain); a model level is taken at its height in F's run where the
    two runs' levels differ."""
    _other_has(F, F2, name)
    r, r2 = F.run, F2.run
    if mode == "level" and F[name].ndim == 3 and not same_levels(r, r2):
        mode, level = "height", float(r.z[int(level)])
    b = F2.plane(name, t2, mode, level, storm=fstorm)
    if r2 is r or (same_grid(r.xh, r2.xh) and same_grid(r.yh, r2.yh)):
        return b
    return regrid(b, r2.xh, r2.yh, r.xh, r.yh).astype(np.float32)


# ------------------------------------------------------------ cross-section
def section_coords(run, A, B, max_pts=1200):
    """(s, fi, fj, (ex, ey)): distances along the section A-B (km), its points as
    fractional grid indices, and its direction.  A run with no grid gives its own
    points (run.section_points) as x, y km in place of fi, fj, which only the functions
    here (sample_section, section_field) take."""
    if not run.grid:
        return run.section_points(A, B, max_pts)
    (xa, ya), (xb, yb) = A, B
    L = math.hypot(xb - xa, yb - ya)
    # (as fine as the finest cells: a stretched grid's are where its storm is)
    n = int(min(max_pts, max(2, math.ceil(L / (min(run.dx_min, run.dy_min) / 1000.0)) + 1)))
    s = np.linspace(0.0, L, n)
    xp = xa + (xb - xa) * s / max(L, 1e-9)
    yp = ya + (yb - ya) * s / max(L, 1e-9)
    fi, fj = run.fi(xp), run.fj(yp)
    return s, fi, fj, ((xb - xa) / max(L, 1e-9), (yb - ya) / max(L, 1e-9))


def section_ground(run, fi, fj):
    """Ground height (km above sea level) along a section line: zero on a flat run."""
    if not run.terrain:
        return np.zeros(np.size(fi))
    return map_coordinates(np.asarray(run.terrain_height(), np.float64),
                           np.stack([np.asarray(fj, float), np.asarray(fi, float)]),
                           order=1, mode="nearest")


def section_span(run, fi, fj, ztop):
    """(bottom, top, ground) of a section's height axis (km).  Flat run: 0 to ztop
    above ground, ground None.  Terrain run: above sea level, from the lowest ground
    along the line (rounded down to 0.1 km) to ztop (ztop above that bottom when ztop
    is not at least 0.5 km over it), with the ground along the line."""
    if not run.terrain:
        return 0.0, float(ztop), None
    ground = section_ground(run, fi, fj)
    z0 = math.floor(float(ground.min()) * 10.0) / 10.0
    top = float(ztop) if ztop >= z0 + 0.5 else z0 + float(ztop)
    return z0, top, ground


def sample_section(run, vol, fi, fj, zq, t=None):
    """Bilinear sampling along the line, then linear in z onto zq (km).  On a terrain
    run with t: each column on its own heights at time t, zq above sea level, NaN under
    the ground (between the ground and the lowest level: the lowest level's value).
    vol: the field's volume, or a function (fi, fj) -> its (nk, n) columns at those
    points, bilinear (section_columns: a field too large for the 3D cache).
    A run with no grid: fi, fj are x, y km (section_coords), vol its native volume at
    time t, sampled by the run (run.sample_section)."""
    if not run.grid:
        return run.sample_section(vol, t, fi, fj, zq)
    lazy = callable(vol)
    sec = np.asarray(vol(fi, fj)) if lazy else None
    nk = sec.shape[0] if lazy else vol.shape[0]
    if not lazy or (run.terrain and t is not None):
        kk = np.repeat(np.arange(nk)[:, None], fi.size, axis=1)
        coords = np.stack([kk, np.broadcast_to(fj, kk.shape), np.broadcast_to(fi, kk.shape)])
    if not lazy:
        sec = map_coordinates(vol, coords, order=1, mode="nearest")  # (nk, n)
    if run.terrain and t is not None:
        Z = map_coordinates(np.asarray(run.heights(t, "msl")), coords, order=1,
                            mode="nearest")
        out = np.empty((np.size(zq), fi.size), np.float32)
        for c in range(fi.size):
            out[:, c] = np.interp(zq, Z[:, c], sec[:, c])
        out[np.asarray(zq)[:, None] < section_ground(run, fi, fj)[None, :]] = np.nan
        return out
    kf = np.interp(zq, run.z, np.arange(nk))
    k0 = np.clip(np.floor(kf).astype(int), 0, nk - 2)
    w = (kf - k0)[:, None]
    return ((1 - w) * sec[k0] + w * sec[k0 + 1]).astype(np.float32)


def section_columns(F, name, t, zq, storm=None):
    """What sample_section takes in place of a field's volume when the section's
    fields do not fit the 3D cache (Fields.fits): a function (fi, fj) -> the field's
    (nk, n) columns at those points, read without any whole volume (Fields.along).
    On a flat run the levels above the section's top zq are not read (NaN)."""
    run = F.run
    nk = run.nk
    k1 = nk if run.terrain else min(nk, int(np.searchsorted(run.z, np.max(zq))) + 2)

    def columns(fi, fj):
        a = F.along(name, t, fi, fj, storm, 0, k1)
        if k1 < nk:
            a = np.concatenate([a, np.full((nk - k1, a.shape[1]), np.nan, np.float32)])
        return a
    return columns


def section_field(F, name, t, fi, fj, zq, storm=None, whole=True):
    """Field `name` (display units) of F at time t on the section line (fi, fj) and
    heights zq (sample_section).  whole: from its volume, which the caller found to
    fit the 3D cache with the rest it draws (Fields.fits); else from the columns
    along the line only (section_columns)."""
    run = F.run
    if whole or not run.grid:  # (no grid: its volumes, never columns)
        return F.take(name, t, lambda v: sample_section(run, v, fi, fj, zq, t), storm)
    return sample_section(run, section_columns(F, name, t, zq, storm), fi, fj, zq, t)
