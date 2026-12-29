"""Columns of model levels: heights, layers, thickness, vertical interpolation and winds in them."""

import numpy as np

def _wind(f, c):  # ground-relative
    return f("u") + c["umove"], f("v") + c["vmove"]


def bulk_shear(u, v, zk, top):
    """|V(top) − V(lowest level)| of (L, ...) winds on levels zk (km)."""
    return np.hypot(at_height(u, zk, top) - u[0], at_height(v, zk, top) - v[0])


def helicity(u, v, zk, top, storm):
    """Storm-relative helicity from the lowest level to top km:
    Σ (u_k+1 − cx)(v_k − cy) − (u_k − cx)(v_k+1 − cy).  zk: (L,) or each column's
    (L, ...) heights."""
    if np.ndim(zk) > 1:
        return _helicity_columns(u - storm[0], v - storm[1], np.asarray(zk, np.float64),
                                 top)
    u = layer_points(u - storm[0], zk, top)
    v = layer_points(v - storm[1], zk, top)
    return (u[1:] * v[:-1] - u[:-1] * v[1:]).sum(axis=0)


def _helicity_columns(u, v, zk, top):
    """helicity of (L, ...) storm-relative winds on each column's own heights zk:
    the pairs of levels below top, then the highest of those with the wind at top."""
    pair = u[1:] * v[:-1] - u[:-1] * v[1:]
    out = np.where(zk[1:] < top, pair, 0.0).sum(axis=0)
    nb = (zk < top).sum(axis=0)
    kl = np.maximum(nb - 1, 0)[None]
    ul, vl = np.take_along_axis(u, kl, 0)[0], np.take_along_axis(v, kl, 0)[0]
    ut, vt = at_height(u, zk, top), at_height(v, zk, top)
    return out + np.where(nb > 0, ut * vl - ul * vt, 0.0)


def wind_profile(f, c, sfc):
    """(u, v, zk) ground-relative winds of a column field's levels, starting with the
    10 m winds (u10, v10 roles) when sfc and the lowest level is above 10 m."""
    u, v = _wind(f, c)
    zk = c["zk"]
    if not sfc or np.min(zk[0]) <= 0.01:
        return u, v, zk
    u10 = f("u10")[0] + c["umove"]  # (2D: a column field gets it as one level)
    v10 = f("v10")[0] + c["vmove"]
    z10 = np.full_like(np.asarray(zk[:1], np.float64), 0.01)
    return (np.concatenate([np.broadcast_to(u10, u.shape[1:])[None], u]),
            np.concatenate([np.broadcast_to(v10, v.shape[1:])[None], v]),
            np.concatenate([z10, np.asarray(zk, np.float64)]))


def sounding_wind10(run, t, box=None):
    """(u, v) ground-relative 10 m winds for a sounding of run at time index t (thermo.
    analyze's wind10): the mean over box (i0, i1, j0, j1), or over the domain; None
    where the data type has none (the roles u10, v10) or they are not finite."""
    cat = run.catalog
    names = [cat.name("u10"), cat.name("v10")]
    if None in names or not all(run.has(n) for n in names):
        return None
    out = []
    for n, move in zip(names, (run.umove, run.vmove)):
        a = np.asarray(run.read_level(n, t), np.float64)
        if box is not None:
            i0, i1, j0, j1 = box
            a = a[j0:j1, i0:i1]
        out.append(float(np.nanmean(a)) + float(move) if a.size else np.nan)
    return tuple(out) if np.all(np.isfinite(out)) else None


def finite_sample(a, n=200000):
    """About n of a's finite values, evenly spaced (for percentiles of a large array:
    the stride is taken before the finite test, so no full-size copy is made)."""
    a = np.asarray(a).ravel()
    sub = a[:: max(1, a.size // n)]
    return sub[np.isfinite(sub)]


def column_stride(run):
    """Columns apart of the costly column fields' computed columns: the column_stride
    setting; auto: the smallest that keeps them to about 250 000 (1 up to 500 x 500)."""
    from .. import config
    s = config.get("column_stride")
    if s == "auto":
        s = int(np.ceil(np.sqrt(run.ni * run.nj / 250000.0)))
    return max(1, int(s))


def stride_cols(lo, hi, n, s):
    """Points lo..hi-1 (of n along an axis) on a stride s: each s-wide block (from 0)
    takes the value at its middle point.  Returns (r0, r1, take, back): read r0..r1,
    keep `take` of those (relative to r0); back[i - lo] is point i's among the kept."""
    idx = np.minimum((np.arange(lo, hi) // s) * s + s // 2, n - 1)
    u, back = np.unique(idx, return_inverse=True)
    return int(u[0]), int(u[-1]) + 1, u - u[0], back


def at_height(a, zk, h):
    """(L, ...) values a on levels zk (km; (L,), or (L, ...): each column's own)
    linearly interpolated to height h km, held at the end levels beyond them."""
    zk = np.asarray(zk, dtype=np.float64)
    if zk.ndim > 1:
        L = zk.shape[0]
        if L == 1:
            return a[0]
        k1 = np.clip((zk < h).sum(axis=0), 1, L - 1)[None]
        z0, z1 = np.take_along_axis(zk, k1 - 1, 0)[0], np.take_along_axis(zk, k1, 0)[0]
        with np.errstate(divide="ignore", invalid="ignore"):
            w = np.clip((h - z0) / (z1 - z0), 0.0, 1.0)
        w = np.where(np.isfinite(w), w, 0.0)
        return (1.0 - w) * np.take_along_axis(a, k1 - 1, 0)[0] + \
            w * np.take_along_axis(a, k1, 0)[0]
    if zk.size == 1 or h <= zk[0]:
        return a[0]
    if h >= zk[-1]:
        return a[-1]
    k = int(np.searchsorted(zk, h)) - 1
    w = (h - zk[k]) / (zk[k + 1] - zk[k])
    return (1.0 - w) * a[k] + w * a[k + 1]


def layer_points(a, zk, top):
    """(P, ...) a from the lowest level up to height top km: the levels below it, then
    its value at top (interpolated)."""
    zk = np.asarray(zk, dtype=np.float64)
    below = np.flatnonzero(zk < top)
    if below.size == 0:
        return a[:1]
    return np.concatenate([a[below], at_height(a, zk, top)[None]])


def layer_top(d, run):
    """Top (km) of column field d's layer (None: the model top)."""
    return float(run.zf[-1]) if d.layer[1] is None else float(d.layer[1])


def layer_faces(zf, ks):
    """(bottoms, tops) km of the cells of levels ks, from cell faces zf ((nk + 1,), or
    each column's (nk + 1, ...)): a column field's c["faces"] (user layer functions)."""
    zf, ks = np.asarray(zf, dtype=np.float64), np.asarray(ks, dtype=np.int64)
    return zf[ks], zf[ks + 1]


def column_levels(z, zf, z0, z1, edges=False):
    """(ks, dz) of a column layer z0..z1 km AGL (z1 None: the model top): the model
    levels (heights z, km) whose cells (between the zf levels) reach into it, and each
    one's thickness inside it (m), so sum(dz * f[ks]) integrates f over the layer.
    edges: also the level below and above those (where there is one), thickness 0."""
    zf = np.asarray(zf, dtype=np.float64)
    top = zf[-1] if z1 is None else float(z1)
    lo, hi = np.clip(zf[:-1], z0, top), np.clip(zf[1:], z0, top)
    ks = np.flatnonzero(hi > lo)
    if ks.size == 0:  # (a layer thinner than nothing: the nearest level)
        ks = np.array([int(np.argmin(np.abs(np.asarray(z) - z0)))])
        return [int(ks[0])], np.zeros(1)
    dz = 1000.0 * (hi - lo)[ks]
    if edges:
        lo_k, hi_k = int(ks[0]) - 1, int(ks[-1]) + 1
        if lo_k >= 0:
            ks, dz = np.concatenate([[lo_k], ks]), np.concatenate([[0.0], dz])
        if hi_k < len(zf) - 1:
            ks, dz = np.concatenate([ks, [hi_k]]), np.concatenate([dz, [0.0]])
    return [int(k) for k in ks], dz


def column_levels_3d(Z, Zw, z0, z1, edges=False):
    """column_levels on a terrain run's own heights: Z (nk, ...) of the levels and Zw
    (nk + 1, ...) of the cell faces (km above ground).  Returns (ks, dz, zk): the
    levels whose cells reach into the layer in any column (with edges also the one
    below and above those), each one's thickness in it in every column ((L, ...) m, 0
    where outside it) and their heights ((L, ...) km)."""
    Zw = np.asarray(Zw, dtype=np.float64)
    top = Zw[-1] if z1 is None else float(z1)
    lo, hi = np.clip(Zw[:-1], z0, top), np.clip(Zw[1:], z0, top)
    th = hi - lo
    ks = np.flatnonzero((th > 0).reshape(th.shape[0], -1).any(axis=1))
    if ks.size == 0:  # (a layer thinner than nothing: the nearest level)
        k = int(np.argmin(np.abs(np.asarray(Z).reshape(len(Z), -1).mean(axis=1) - z0)))
        return [k], np.zeros((1,) + th.shape[1:]), np.asarray(Z[k:k + 1], np.float64)
    ks = list(range(int(ks[0]), int(ks[-1]) + 1))
    if edges:
        ks = ([ks[0] - 1] if ks[0] > 0 else []) + ks + \
            ([ks[-1] + 1] if ks[-1] + 1 < th.shape[0] else [])
    return ks, 1000.0 * th[ks], np.asarray(Z, np.float64)[ks]


def layer_sum(dz, a):
    """Σ dz a over a column field's levels: dz (L,) or each column's (L, ...)."""
    dz = np.asarray(dz)
    return np.tensordot(dz, a, axes=1) if dz.ndim == 1 else (dz * a).sum(axis=0)


def ddz_volume(b, z):
    """∂/∂z (per m) of a volume (nk, ...) on heights z (km): (nk,) as np.gradient, or
    each column's own (nk, ...) with the same centred / one-sided differences."""
    z = np.asarray(z)
    if z.ndim == 1:
        return np.gradient(b, 1000.0 * z, axis=0)
    out = np.empty(b.shape, dtype=np.float32)
    for k in range(b.shape[0]):
        out[k] = ddz_level(lambda kk: b[kk], z, k)
    return out


def ddz_level(f, z, k):
    """∂/∂z (per m) on model level k of f(level) -> plane, on levels z (km): centred
    on the stretched levels inside, one-sided at the bottom and top (as np.gradient of
    the volume, so maps, sections and series agree)."""
    nk = len(z)
    k = min(max(int(k), 0), nk - 1)
    lo, hi = max(k - 1, 0), min(k + 1, nk - 1)
    if lo == hi:
        return np.zeros_like(f(k))
    if lo == k or hi == k:
        return (f(hi) - f(lo)) / (1000.0 * (z[hi] - z[lo]))
    hl, hr = z[k] - z[lo], z[hi] - z[k]  # (km)
    return (hl * hl * f(hi) - hr * hr * f(lo) + (hr * hr - hl * hl) * f(k)) / \
        (1000.0 * hl * hr * (hl + hr))
