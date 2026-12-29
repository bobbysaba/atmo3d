"""Sets of parcels (parcels.py): choosing them by a rule, and keeping them in files.

Selections (select) pick parcels by a rule at one parcel time: a box and/or a height
range, a disc or ball around a point, value ranges of parcel variables, then at most
`cap` of them (every n-th, or a random sample).  When the parcels were seeded on a
regular lattice (detected from the first time and cached) and the rule is at that time,
the box / height / point part is index arithmetic and reads nothing.  The result is a
ParcelSet (IDs, name, rule), saved under <exports_dir>/<run>/parcels.
"""

import glob
import hashlib
import json
import os
import re

import numpy as np

from atmo3d.core.run import temp_name
from .parcel_vars import _lock


def _detect_lattice(x, y, z):
    """Lattice parameters if parcel k sits at (x0 + i dx, y0 + j dy, z0 + l dz) with
    k = i + nx (j + ny l), else None."""
    n = len(x)
    if n < 2 or not (np.isfinite(x).all() and np.isfinite(y).all() and np.isfinite(z).all()):
        return None
    yz = np.flatnonzero((y != y[0]) | (z != z[0]))
    nx = int(yz[0]) if len(yz) else n
    zz = np.flatnonzero(z != z[0])
    nxy = int(zz[0]) if len(zz) else n
    if nxy % nx or n % nxy:
        return None
    ny, nz = nxy // nx, n // nxy
    k = np.arange(n)
    lat = dict(x0=float(x[0]), dx=float(x[nx - 1] - x[0]) / max(nx - 1, 1), nx=nx,
               y0=float(y[0]), dy=float(y[nxy - nx] - y[0]) / max(ny - 1, 1), ny=ny,
               z0=float(z[0]), dz=float(z[n - nxy] - z[0]) / max(nz - 1, 1), nz=nz)
    for c, arr, idx, nn in (("x", x, k % nx, nx), ("y", y, (k // nx) % ny, ny),
                            ("z", z, k // nxy, nz)):
        d = lat["d" + c]
        if nn > 1 and d <= 0:
            return None
        tol = 1e-3 * d if d else 1e-6
        if np.max(np.abs(arr - (lat[c + "0"] + d * idx))) > max(tol, 1e-6):
            return None
    return lat


def _lattice_axis(v0, d, n, lo, hi):
    """Indices of lattice points v0 + i d within [lo, hi]."""
    if n == 1 or d == 0:
        return np.arange(1) if lo - 1e-9 <= v0 <= hi + 1e-9 else np.arange(0)
    i0 = int(np.clip(np.ceil((lo - v0) / d - 1e-6), 0, n))
    i1 = int(np.clip(np.floor((hi - v0) / d + 1e-6), -1, n - 1))
    return np.arange(i0, i1 + 1)


def _lattice_pick(lat, box, zr):
    """(ids, x, y, z) of the lattice points in box (x0, x1, y0, y1) and height range."""
    big = (-np.inf, np.inf)
    bx = (box[0], box[1]) if box else big
    by = (box[2], box[3]) if box else big
    i = _lattice_axis(lat["x0"], lat["dx"], lat["nx"], *bx)
    j = _lattice_axis(lat["y0"], lat["dy"], lat["ny"], *by)
    k = _lattice_axis(lat["z0"], lat["dz"], lat["nz"], *(zr or big))
    K, J, I = np.meshgrid(k, j, i, indexing="ij")
    ids = (I + lat["nx"] * (J + lat["ny"] * K)).ravel().astype(np.int64)
    return (ids, (lat["x0"] + lat["dx"] * I).ravel(), (lat["y0"] + lat["dy"] * J).ravel(),
            (lat["z0"] + lat["dz"] * K).ravel())


class ParcelSet:
    """Selected parcels: sorted parcel indices, a name, and the rule that chose them
    (`matched` parcels met it before the cap)."""

    def __init__(self, ids, name="parcels", rule=None, matched=None, provenance=None):
        self.ids = np.unique(np.asarray(ids, dtype=np.int64))
        self.name, self.rule = name, dict(rule or {})
        self.provenance = dict(provenance or {})
        self.matched = len(self.ids) if matched is None else int(matched)
        self.key = hashlib.sha1(self.ids.tobytes()).hexdigest()[:16]

    @property
    def selection(self):
        """Selection metadata, including non-replayable subset filters."""
        return self.rule or self.provenance.get("filter", {})

    def __len__(self):
        return len(self.ids)

    def __repr__(self):
        return f"ParcelSet({self.name!r}, {len(self)} of {self.matched})"

    def save(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = temp_name(path, ".tmp.npz")
        np.savez_compressed(tmp, ids=self.ids, meta=json.dumps(
            dict(name=self.name, rule=self.rule, matched=self.matched, provenance=self.provenance)))
        os.replace(tmp, path)
        return path

    @classmethod
    def load(cls, path):
        with np.load(path) as f:
            meta = json.loads(str(f["meta"]))
            return cls(f["ids"], meta["name"], meta.get("rule"), meta.get("matched"),
                       meta.get("provenance"))


def sets_dir(run_path):
    from atmo3d import config
    return config.exports_dir(run_path, "parcels")


def set_path(run_path, name):
    safe = re.sub(r"[^\w.-]+", "_", name).strip("_") or "parcels"
    return os.path.join(sets_dir(run_path), safe + ".npz")


def save_set(run_path, pset):
    return pset.save(set_path(run_path, pset.name))


def list_sets(run_path):
    """Paths of the run's saved parcel sets."""
    return sorted(glob.glob(os.path.join(sets_dir(run_path), "*.npz")))


def normalize(rule):
    """The rule with only the keys that matter, rounded (what a set remembers)."""
    r = {}
    if rule.get("t") is not None:
        r["t"] = round(float(rule["t"]), 3)
    if rule.get("box"):
        x0, x1, y0, y1 = (float(v) for v in rule["box"])
        r["box"] = [round(min(x0, x1), 4), round(max(x0, x1), 4),
                    round(min(y0, y1), 4), round(max(y0, y1), 4)]
    if rule.get("z"):
        r["z"] = sorted(round(float(v), 4) for v in rule["z"])
    if rule.get("near"):
        r["near"] = [round(float(v), 4) for v in rule["near"]]
        if len(r["near"]) not in (3, 4):
            raise ValueError("near is [x, y, r] or [x, y, z, r] (km)")
    w = [dict(var=c["var"], min=None if c.get("min") is None else float(c["min"]),
              max=None if c.get("max") is None else float(c["max"]))
         for c in rule.get("where") or ()]
    if w:
        r["where"] = w
    r["cap"] = int(rule.get("cap") or 0)
    r["sample"] = rule.get("sample") or "stride"
    if r["sample"] not in ("stride", "random"):
        raise ValueError(f"unknown sample {r['sample']!r}")
    if r["sample"] == "random":
        r["seed"] = int(rule.get("seed") or 0)
    return r


def select(pf, rule, name="parcels", *, source=None):
    """A ParcelSet of the parcels meeting `rule` at one parcel time:
      t      model time (s), snapped to the nearest parcel time (None: the first)
      box    [x0, x1, y0, y1] km;  z  [z0, z1] km
      near   [x, y, r] (disc) or [x, y, z, r] (ball), km
      where  [{var, min, max}]: parcel variables or sampled @fields (None: open)
      cap    at most this many (0: all), every n-th (sample 'stride') or a random
             sample ('random', seed)
    If source is given, restrict matches to its IDs before sampling. The
    resulting IDs are authoritative because the filter alone cannot replay them.
    Only the parts given apply.  At the first time of a lattice-seeded file the box /
    height / point part reads nothing."""
    r = normalize(rule)
    ti = 0 if r.get("t") is None else pf.nearest(r["t"])
    r["t"] = round(float(pf.times[ti]), 3)
    box, zr, near = r.get("box"), r.get("z"), r.get("near")
    if near:  # its bounding box narrows the candidates first
        nx, ny, rad = near[0], near[1], near[-1]
        nb = [nx - rad, nx + rad, ny - rad, ny + rad]
        box = nb if not box else [max(box[0], nb[0]), min(box[1], nb[1]),
                                  max(box[2], nb[2]), min(box[3], nb[3])]
        if len(near) == 4:
            nz = [near[2] - rad, near[2] + rad]
            zr = nz if not zr else [max(zr[0], nz[0]), min(zr[1], nz[1])]
    lat = pf.lattice() if ti == 0 and (box or zr) else None
    if source is not None and not (box or zr):
        ids = source.ids
    elif lat:
        ids, x, y, z = _lattice_pick(lat, box, zr)
    else:
        ids = np.arange(pf.n, dtype=np.int64)
        x = y = z = None
        if box or zr:
            X, Y, Z = pf.positions(ti)
            ok = np.ones(pf.n, dtype=bool)
            if box:
                ok &= (X >= box[0]) & (X <= box[1]) & (Y >= box[2]) & (Y <= box[3])
            if zr:
                ok &= (Z >= zr[0]) & (Z <= zr[1])
            ids, x, y, z = ids[ok], X[ok], Y[ok], Z[ok]
    if near:
        d2 = (x - near[0]) ** 2 + (y - near[1]) ** 2
        if len(near) == 4:
            d2 = d2 + (z - near[2]) ** 2
        ids = ids[d2 <= near[-1] ** 2]
    if source is not None and (box or zr):
        ids = np.intersect1d(ids, source.ids, assume_unique=True)
    for c in r.get("where", ()):
        if not len(ids):
            break
        v = pf.selection_values(c["var"], ids, ti)
        ok = np.isfinite(v)
        if c["min"] is not None:
            ok &= v >= c["min"]
        if c["max"] is not None:
            ok &= v <= c["max"]
        ids = ids[ok]
    ids = np.sort(ids)
    matched = len(ids)
    if r["cap"] and matched > r["cap"]:
        if r["sample"] == "random":
            ids = np.sort(np.random.default_rng(r["seed"]).choice(ids, r["cap"],
                                                                  replace=False))
        else:
            ids = ids[np.linspace(0, matched - 1, r["cap"]).round().astype(np.int64)]
    if source is not None:
        return ParcelSet(ids, name, matched=matched, provenance=dict(
            source=source.name, membership=source.key, filter=r, parcel_count=int(pf.n)))
    return ParcelSet(ids, name, r, matched)


def chosen(pf, rule=None, ids=None, name="parcels"):
    """The ParcelSet of `rule` (select; the last few kept, as a figure redraws them at
    every time), or of the parcel indices `ids` without one."""
    if not rule:
        return ParcelSet(ids if ids is not None else [], name)
    key = json.dumps(normalize(rule), sort_keys=True)
    with _lock:
        ps = pf._chosen.get(key)
        if ps is not None:
            pf._chosen.move_to_end(key)
    if ps is None:
        ps = select(pf, rule, name)
        with _lock:
            pf._chosen[key] = ps
            while len(pf._chosen) > 16:
                pf._chosen.popitem(last=False)
    return ParcelSet(ps.ids, name, ps.rule, ps.matched)
