"""Trajectories as they are drawn: thinned, joined over periodic edges, at a time, on a section, and
in a frame that moves with the storm (parcels.py reads them)."""

import numpy as np


# ------------------------------------------------------------------ drawing helpers
def value_range(arrays):
    """2nd–98th percentile of the finite values (symmetric about 0 when they straddle
    it): the colour range of parcels coloured by a variable."""
    v = np.concatenate([np.asarray(a, dtype=np.float32).ravel() for a in arrays]) \
        if len(arrays) else np.zeros(0, np.float32)
    v = v[np.isfinite(v)]
    if not len(v):
        return 0.0, 1.0
    lo, hi = (float(x) for x in np.percentile(v, [2, 98]))
    if lo < 0 < hi:
        m = max(-lo, hi)
        lo, hi = -m, m
    return (lo, hi) if hi > lo else (lo - 0.5, lo + 0.5)


def thin_times(sl, ncols, budget):
    """Parcel time indices of window sl to draw for ncols parcels: every n-th, so that
    there are at most about `budget` segments, and always the last."""
    a, b = sl.start or 0, sl.stop or 0
    if b - a < 1:
        return np.arange(0)
    every = max(1, int(np.ceil((b - a - 1) * max(ncols, 1) / budget)))
    idx = np.arange(a, b)[::every]
    return idx if idx[-1] == b - 1 else np.append(idx, b - 1)


def joined(x, y, per):
    """(nt-1, n): consecutive points (nt, n) both there and not across a periodic wrap."""
    ok = np.isfinite(x[:-1]) & np.isfinite(x[1:]) & np.isfinite(y[:-1]) & np.isfinite(y[1:])
    px, py = per or (None, None)
    if px:
        ok &= np.abs(x[1:] - x[:-1]) <= 0.5 * px
    if py:
        ok &= np.abs(y[1:] - y[:-1]) <= 0.5 * py
    return ok


def period(run):
    """(Lx, Ly) km of a doubly periodic domain (wbc = sbc = 1); a side that is not
    periodic is None; None when neither is."""
    nml = run.nml
    px = int(nml.get("wbc", 0)) == 1 and int(nml.get("ebc", 0)) == 1
    py = int(nml.get("sbc", 0)) == 1 and int(nml.get("nbc", 0)) == 1
    if not (px or py):
        return None
    ex, ey = run.x_edges, run.y_edges  # (edge to edge: a stretched grid's too)
    return (float(ex[-1] - ex[0]) if px else None, float(ey[-1] - ey[0]) if py else None)


def at_time(pf, a, t, interp=True, per=None, axis=None):
    """Values of a trajectory array a (nt, n) at model time t (s): interpolated between
    the parcel times around t (interp) or at the one at or before t.  NaN outside the
    parcel times.  per/axis: the period (km) of a position axis, so a parcel that
    wrapped across the boundary between the two times takes the nearer value."""
    if not interp:
        i = pf.index_before(t)
        return np.full(a.shape[1], np.nan, np.float32) if i is None else a[i]
    b = pf.bracket(t)
    if b is None:
        return np.full(a.shape[1], np.nan, np.float32)
    i0, i1, w = b
    if i0 == i1 or w == 0.0:
        return a[i0]
    out = (1.0 - w) * a[i0] + w * a[i1]
    if per:
        jump = np.abs(a[i1] - a[i0]) > 0.5 * per
        out[jump] = (a[i0] if w < 0.5 else a[i1])[jump]
    return out.astype(np.float32)


# ------------------------------------------------------------------ moving frames
# Trajectories seen from a frame moving with the storm: each point is moved back by how
# far the storm went across the grid between the reference time (the shown or panel
# time) and its parcel time, so at the reference time the parcels are where they are on
# the map, and their tails show the paths relative to the storm.
FRAMES = {"grid": "the grid", "track": "the tracked storm", "motion": "a set motion"}


def frame_shift(pf, run, t_ref, frame="grid", motion=None, fixes=None):
    """How far a frame moving with the storm went across the grid from model time
    t_ref (s) to each parcel time: (dx, dy) km, (nt,) float32 each, or None (the grid
    itself, no motion relative to it, or a track of fewer than two fixes).  frame
    "motion": at the ground-relative motion (u, v) m/s; "track": with the tracked
    storm's centre (fixes {t: fix}, grid km), linear between fixes, and on at the
    motion between the end fixes before the first and after the last."""
    t = np.asarray(pf.times, dtype=np.float64)
    if frame == "motion" and motion is not None:
        u, v = float(motion[0]) - run.umove, float(motion[1]) - run.vmove
        if not (np.isfinite(u) and np.isfinite(v)) or (u == 0.0 and v == 0.0):
            return None
        dt = (t - float(t_ref)) / 1000.0
        return (u * dt).astype(np.float32), (v * dt).astype(np.float32)
    if frame == "track":
        ts = sorted(fixes or {})
        if len(ts) < 2:
            return None
        tt = np.array([run.times[s] for s in ts], dtype=np.float64)

        def at(c, tq):
            out = np.interp(tq, tt, c)
            lo, hi = tq < tt[0], tq > tt[-1]
            out[lo] = c[0] + (tq[lo] - tt[0]) * (c[1] - c[0]) / (tt[1] - tt[0])
            out[hi] = c[-1] + (tq[hi] - tt[-1]) * (c[-1] - c[-2]) / (tt[-1] - tt[-2])
            return out

        ref = np.array([float(t_ref)])
        d = []
        for k in ("x", "y"):
            c = np.array([fixes[s][k] for s in ts], dtype=np.float64)
            d.append((at(c, t) - at(c, ref)[0]).astype(np.float32))
        return tuple(d)
    return None


def frame_label(frame, motion=None):
    """'moving with the tracked storm' / 'moving at (12, 3) m/s' / '' (the grid)."""
    if frame == "track":
        return "moving with the tracked storm"
    if frame == "motion" and motion is not None:
        return f"moving at ({float(motion[0]):g}, {float(motion[1]):g}) m/s"
    return ""


class Shifted:
    """A trajectory position array (nt, n) seen from a moving frame: a[i] - d[i], made
    when read (indexed on the time axis first), so a large set is not copied whole."""

    def __init__(self, a, d):
        self.a, self.d = a, np.asarray(d, dtype=np.float32)
        self.shape, self.dtype, self.ndim = a.shape, a.dtype, a.ndim

    def __len__(self):
        return len(self.a)

    def __getitem__(self, key):
        out = np.asarray(self.a[key])
        d = self.d[key[0] if isinstance(key, tuple) else key]
        if np.ndim(d):
            d = np.reshape(d, np.shape(d) + (1,) * (out.ndim - np.ndim(d)))
        return (out - d).astype(np.float32, copy=False)

    def __array__(self, dtype=None, copy=None):
        a = self[:]
        return a if dtype is None else a.astype(dtype)


def moving(tr, shift):
    """Trajectories tr ({name: (nt, n)}) with x, y in the moving frame of `shift`
    (frame_shift's; None: tr itself)."""
    if shift is None:
        return tr
    return dict(tr, x=Shifted(tr["x"], shift[0]), y=Shifted(tr["y"], shift[1]))


def heads(pf, traj, t, interp=True, per=None):
    """(x, y, z) km of the parcels at model time t (see at_time); per: period(run)."""
    px, py = per or (None, None)
    return (at_time(pf, traj["x"], t, interp, px), at_time(pf, traj["y"], t, interp, py),
            at_time(pf, traj["z"], t, interp))


def polylines(cols, sl=slice(None), per=None, breaks=None):
    """One NaN-separated line through all trajectories, for drawing as a single glyph:
    {name: 1D array} from {name: (nt, n)} (x and y among them) over parcel times sl,
    broken between parcels and where a parcel wraps across a periodic boundary."""
    x, y = cols["x"][sl], cols["y"][sl]
    nt, n = x.shape
    brk = np.zeros((n, max(nt - 1, 0)), dtype=bool)
    if breaks is not None:
        brk |= breaks.T
    px, py = per or (None, None)
    if px:
        brk |= (np.abs(np.diff(x, axis=0)) > 0.5 * px).T
    if py:
        brk |= (np.abs(np.diff(y, axis=0)) > 0.5 * py).T
    p, t = np.nonzero(brk)
    pos = p * (nt + 1) + t + 1
    out = {}
    for name, a in cols.items():
        a = a[sl]
        flat = np.concatenate([a.T, np.full((n, 1), np.nan, np.float32)], axis=1).ravel()
        out[name] = np.insert(flat, pos, np.nan)
    return out


def section_xy(x, y, A, B):
    """(s, d) km of points (x, y) against the section A → B (km): the distance along it
    from A (the section's own axis) and the signed distance off it (+: left of A → B)."""
    (xa, ya), (xb, yb) = A, B
    L = max(float(np.hypot(xb - xa, yb - ya)), 1e-9)
    ex, ey = (xb - xa) / L, (yb - ya) / L
    dx, dy = np.asarray(x) - xa, np.asarray(y) - ya
    return dx * ex + dy * ey, dy * ex - dx * ey
