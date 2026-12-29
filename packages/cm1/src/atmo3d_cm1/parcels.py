"""Parcel (trajectory) output: CM1's cm1out_pdata.nc (iprcl = 1).

Layout, as CM1 writes it: dimension xh is the parcel number (n parcels; the "xh"
variable holds 1..n), yh = zh = 1, time; every variable is (time, xh): x, y, z (m; z
above sea level), u, v, w, th, prs, ...  The global missing_value marks parcels without
a value; parcels that leave an open domain are written as -1e30.  Both read as NaN.
A run's parcel output may be split over several files (Settings: parcel_glob, e.g. one
per restart): they are joined by time, a later file winning where times overlap.

Parcel times are their own axis, usually much finer than the 3D output: nothing here
assumes they equal run.times.  A viewer time picks the parcel time at or before it, or
interpolates between the two around it (heads).

Reads.  The files are uncompressed, chunked one time per chunk, so a range of parcels at
a range of times can be read without reading whole chunks; but every (time, range) read
pays a seek (~30 ms on a parallel filesystem), while a whole time of one variable of
10 M parcels (43 MB) takes ~0.3 s.  So the parcels wanted are grouped into contiguous
runs of IDs, runs closer than GAP IDs are merged (reading through the gap is cheaper
than another seek), and each run is read for all its times at once, in blocks of at
most BLOCK bytes.  Few clustered parcels cost a few seeks per time; many scattered ones
cost whole time slices.  Trajectories of a parcel set are kept in memory and in the
cache folder (Settings: cache_dir), so they are read once.

Positions are returned in km (x, y as the 3D grid's xh, yh; z above sea level), other
variables in their file units.

Gridded fields along the trajectories.  A parcel variable "@<field>" is a field of the
run's 3D output (native, derived or a derivative, as named in Fields) sampled at the
parcels' positions: trilinear in space, and at a parcel time between two 3D outputs
linear in time between the values of the two fields at the parcel's position then.
Parcel times outside the 3D outputs' span are NaN.  Each 3D time's field is read once
for all parcel times around it; the result is cached like a trajectory (keyed also by
the 3D files, so rewritten files are sampled again).  Heights: the parcel's z against
the grid's z, which are the same without terrain; on a terrain run against the level
heights of the parcel's column at that 3D time (z above sea level).

Traced trajectories.  A model that writes no parcel output (WoFS: run.traced_parcels)
gets parcels atmo3d traces itself through the 3D winds (atmo3d_cm1.trajcalc), written in
this same layout to the cache folder and read by the same code (trajcalc.Traced).

What is not reading lives beside this file, and is reached through it (parcels.<name>): the
variables and what is computed along the parcels (parcel_vars), selections and saved sets
(parcel_sets), helpers for drawing and moving frames (parcel_frames), export (parcel_export).
"""

import glob
import hashlib
import json
import os
import re
from collections import OrderedDict

import netCDF4
import numpy as np

from atmo3d.core.run import ahead, ahead_width, IO_LOCK, temp_name
from .parcel_vars import (  # noqa: F401
    ALONG, BLOCK, BUDGET, BUDGET_NEEDS, d_dt, derived_choices, GRID, grid_field, _lock, POS,
    ref_index, SINCE, since, var_choices, var_label, VORTICITY, _vorticity)
from .parcel_sets import (  # noqa: F401
    chosen, _detect_lattice, list_sets, normalize, ParcelSet, save_set, select, set_path, sets_dir)
from .parcel_frames import (  # noqa: F401
    at_time, frame_label, frame_shift, FRAMES, heads, joined, moving, period, polylines,
    section_xy, Shifted, thin_times, value_range)
from .parcel_export import (  # noqa: F401
    export_bytes, export_column, export_format, EXPORT_FORMATS, export_names, export_path,
    export_set, EXPORT_SKIP, export_times, SR)

CACHE_DIR = None  # None: <cache_dir setting>/parcels (tests point this elsewhere)
GAP = 1 << 20  # parcels: read through gaps between wanted IDs shorter than this
MISSING_ABS = 1e29  # |value| >= this is missing (CM1's -1e30 for parcels that left)


def cache_dir():
    if CACHE_DIR:
        return CACHE_DIR
    from atmo3d import config
    return config.cache_dir("parcels")


def find_files(run_path, pattern=None):
    """The parcel output files of a run folder (Settings: parcel_glob).  (A run whose
    model writes none, run.traced_parcels, gets them traced instead: atmo3d_cm1.trajcalc.)"""
    if pattern is None:
        from atmo3d import config
        pattern = config.get("parcel_glob")
    return sorted(glob.glob(os.path.join(run_path, pattern)))


_open = {}  # run path -> ParcelFile


def offered(run):
    """Whether the run has parcels to choose: parcel output files, or (a model that
    writes none: run.traced_parcels) trajectories atmo3d traces itself, which may be
    turned off for the run (trajcalc.off says why; for_run is then None).  None of it
    for a data type that does not offer parcels (core.capabilities)."""
    if not run.offers("parcels"):
        return False
    return getattr(run, "traced_parcels", False) or bool(find_files(run.path))


def for_run(run, fields=None):
    """The run's ParcelFile (reopened when its files change), or None without any.
    A run whose model writes no parcels (run.traced_parcels) gets trajectories traced
    through its 3D winds (trajcalc.Traced) unless they are turned off for it
    (trajcalc.off).  fields: the run's Fields (for "@<field>" variables; made when first
    needed if not given).  None for a data type that does not offer parcels."""
    if not run.offers("parcels"):
        return None
    traced = getattr(run, "traced_parcels", False)
    files = [] if traced else find_files(run.path)
    if traced:
        from . import trajcalc
        if trajcalc.off(run):
            return None
        sig = trajcalc.signature(run)
    elif not files:
        return None
    else:
        sig = _signature(files)
    with _lock:
        pf = _open.get(run.path)
        if pf is None or pf.sig != sig:
            if traced:
                pf = trajcalc.Traced(run, sig)
            else:
                try:
                    pf = ParcelFile(files)
                except OSError as e:  # (a run still going: the model is writing them)
                    import warnings
                    warnings.warn(f"parcel output not opened now ({e}); reload the run "
                                  f"to try again")
                    return None
            _open[run.path] = pf
        if fields is not None:
            pf.attach(fields)
        elif pf._run is not run:
            pf._run, pf._fields = run, None
    return pf


def _signature(paths):
    return hashlib.sha1(json.dumps(
        [(p, os.path.getsize(p), int(os.path.getmtime(p))) for p in paths]
    ).encode()).hexdigest()[:16]


def _id_runs(ids):
    """[(lo, hi)] half-open ranges covering sorted unique ids, gaps < GAP merged."""
    if len(ids) == 0:
        return []
    cut = np.flatnonzero(np.diff(ids) > GAP) + 1
    starts = np.concatenate([[0], cut])
    ends = np.concatenate([cut, [len(ids)]])
    return [(int(ids[a]), int(ids[b - 1]) + 1) for a, b in zip(starts, ends)]


class ParcelFile:
    """One run's parcel output (one or several files joined by time)."""

    def __init__(self, paths):
        paths = [paths] if isinstance(paths, str) else list(paths)
        if not paths:
            raise FileNotFoundError("no parcel output files")
        parts = []
        self.vars, self.missing, self.n = {}, None, None
        with IO_LOCK:
            for p in paths:
                with netCDF4.Dataset(p) as d:
                    d.set_auto_mask(False)
                    t = np.asarray(d["time"][:], dtype=np.float64)
                    if "x" not in d.variables:
                        raise ValueError(f"{p}: no parcel positions (x)")
                    dim = d["x"].dimensions[-1]
                    n = len(d.dimensions[dim])
                    if self.n is None:
                        self.n, self.dim = n, dim
                    elif n != self.n:
                        raise ValueError(f"{p}: {n} parcels, the other files {self.n}")
                    for name, v in d.variables.items():
                        if v.dimensions[:1] == ("time",) and v.ndim >= 2 \
                                and v.dimensions[-1] == dim and name not in self.vars:
                            self.vars[name] = (getattr(v, "long_name", name),
                                               getattr(v, "units", ""))
                    if self.missing is None and "missing_value" in d.ncattrs():
                        self.missing = np.float32(d.getncattr("missing_value"))
                parts.append((p, t))
        # join by time: each file up to the first time of the next (a restart rewrites
        # from there), keeping the later file's values where they overlap
        parts.sort(key=lambda pt: pt[1][0] if len(pt[1]) else np.inf)
        self.segments, times = [], []  # (path, local i0, local i1, global i0)
        for k, (p, t) in enumerate(parts):
            stop = parts[k + 1][1][0] if k + 1 < len(parts) and len(parts[k + 1][1]) \
                else np.inf
            m = int(np.searchsorted(t, stop - 1e-6))
            if m > 0:
                self.segments.append((p, 0, m, len(times)))
                times.extend(t[:m])
        self.times = np.asarray(times, dtype=np.float64)
        self.paths = [p for p, _ in parts]
        self.sig = _signature(self.paths)
        self._fresh()

    def _fresh(self):
        """What is kept in memory (none of it yet)."""
        self._pos = OrderedDict()  # time index -> (x, y, z) km of every parcel
        self._traj = OrderedDict()  # (set key, name) -> (nt, n) array
        self._traj_bytes = 0
        self._lattice = False  # (not detected yet; None: no lattice)
        self._chosen = OrderedDict()  # json rule -> ParcelSet (chosen())
        self._run = self._fields = None  # the run's 3D output (for_run): "@" variables

    def __repr__(self):
        return f"ParcelFile({self.n} parcels, {len(self.times)} times, {len(self.paths)} file(s))"

    @property
    def nt(self):
        return len(self.times)

    # ------------------------------------------------------------------ variables
    def attach(self, fields):
        """The run's Fields, whose 3D fields "@<field>" samples along trajectories."""
        self._run, self._fields = fields.run, fields

    @property
    def fields(self):
        if self._fields is None and self._run is not None:
            from atmo3d.core.fields import Fields
            self._fields = Fields(self._run)
        return self._fields

    def has(self, name):
        """Whether `name` is a parcel variable: in the output, or "@<field>" of a 3D
        field of the run (not a column field)."""
        f = grid_field(name)
        if not f:
            return name in self.vars or self.computed(name)
        F = self.fields
        return F is not None and f in F and F[f].ndim == 3 and not F[f].column

    def computed(self, name):
        """Whether `name` is computed along the trajectories (ALONG; the output has
        what it needs and no variable of that name)."""
        return name in ALONG and name not in self.vars \
            and all(n in self.vars for n in ALONG[name][0])

    def vorticity_terms(self):
        """Available relative-vorticity rates, with CM1 source terms kept separate."""
        terms = {}
        for component in ("zeta", "xi", "eta"):
            for suffix in ("tilt", "stretch"):
                name = component + suffix
                if self.has(name):
                    terms[name] = VORTICITY[name][1]
            for name in self.vars:
                if name.startswith(component + "ten_"):
                    terms[name] = self.long_name(name) or name
        return terms

    def budget_term(self, name, ids, anchor=None):
        if name not in BUDGET or not self.has_budget() or self.nt < 2:
            raise ValueError("Unavailable vertical acceleration")
        selection = ParcelSet(ids)
        values = self.trajectories(selection, [name])[name]
        return self._contribution(values[:, np.searchsorted(selection.ids, ids)], anchor)

    def vorticity_term(self, name, ids, anchor=None):
        """One tendency or its signed contribution since the exact selection time."""
        if name not in self.vorticity_terms():
            raise ValueError("Unavailable parcel vorticity tendency")
        values = (self.selection_values(name, ids, slice(None)) if self.computed(name)
                  else self.read(name, ids))
        return self._contribution(values, anchor)

    def _contribution(self, values, anchor):
        if anchor is not None:
            i = self.index_before(anchor, tol=0)
            if i is None or self.times[i] != anchor:
                raise ValueError("Selection time missing from parcel output")
        return values if anchor is None else since(self.times, values, i, "int")

    def has_budget(self):
        """Whether the output has what the w budget needs (w, b, vpg)."""
        return all(n in self.vars for n in BUDGET_NEEDS)

    def units(self, name):
        f = grid_field(name)
        if f:
            return self.fields[f].units
        if self.computed(name):
            if name in VORTICITY:
                return "s^-2"
            u = self.vars["w"][1]
            return f"{u}/s" if u else "1/s"
        return "km" if name in POS else self.vars[name][1]

    def long_name(self, name):
        f = grid_field(name)
        if f:
            return self.fields[f].label
        return ALONG[name][2] if self.computed(name) else self.vars[name][0]

    def title(self, name):
        """Axis / colour bar title: "w (m/s)"; a gridded field's own label."""
        f = grid_field(name)
        lab = f"{self.fields[f].label} at the parcels" if f else var_label(name)
        u = self.units(name)
        return f"{lab} ({u})" if u else lab

    def grid_names(self):
        """{label: "@<field>"} of the 3D fields that can be sampled along trajectories."""
        F = self.fields
        if F is None:
            return {}
        from atmo3d.core.fields import listed
        return {f"{d.label} [{d.name}]": GRID + d.name for d in F.defs.values()
                if d.ndim == 3 and not d.column and listed(d)}

    # ------------------------------------------------------------------ times
    def index_before(self, t, tol=0.5):
        """The last parcel time index at or before model time t (s); None before the first."""
        i = int(np.searchsorted(self.times, float(t) + tol, side="right")) - 1
        return i if i >= 0 else None

    def nearest(self, t):
        """The parcel time index nearest model time t (s)."""
        return int(np.argmin(np.abs(self.times - float(t))))

    def bracket(self, t, tol=0.5):
        """(i0, i1, w) with value(t) = (1-w) value[i0] + w value[i1]; None outside the
        parcel times."""
        t = float(t)
        if not self.nt or t < self.times[0] - tol or t > self.times[-1] + tol:
            return None
        i = self.nearest(t)
        if abs(self.times[i] - t) <= tol:
            return i, i, 0.0
        i1 = int(np.searchsorted(self.times, t))  # (strictly inside: 0 < i1 < nt)
        i0 = i1 - 1
        return i0, i1, float((t - self.times[i0]) / (self.times[i1] - self.times[i0]))

    def window(self, t, mode="all", minutes=None, *, anchor=None, after=0):
        """Slice of parcel time indices for a tail drawn at model time t (s): 'all'
        times, 'until' t, or the 'last' `minutes` before t. Fixed windows
        include both endpoints around the snapped selection time (first
        sample for explicit IDs without a recorded selection time)."""
        if mode == "none":
            return slice(0, 0)
        if mode in ("backward", "forward", "around"):
            ref = float(self.times[0 if anchor is None else self.nearest(anchor)])
            start = ref if mode == "forward" else ref - 60 * (minutes or 0)
            end = ref if mode == "backward" else ref + 60 * (after or 0)
            return slice(int(np.searchsorted(self.times, start)),
                         int(np.searchsorted(self.times, end, side="right")))
        if mode == "all":
            return slice(0, self.nt)
        i = self.index_before(t)
        if i is None:
            return slice(0, 0)
        if mode == "last":
            i0 = int(np.searchsorted(self.times, float(t) - 60.0 * float(minutes or 0) - 0.5))
            return slice(i0, i + 1)
        return slice(0, i + 1)

    # ------------------------------------------------------------------ reads
    def _clean(self, a):
        bad = np.abs(a) >= MISSING_ABS
        if self.missing is not None:
            bad |= a == self.missing
        a[bad] = np.nan
        return a

    def read(self, name, ids=None, times=None):
        """Values of variable `name`: (nt, len(ids)) for a range of times (slice or
        None: all), (len(ids),) for one time index.  ids: parcel indices (0-based, any
        order; None: all).  Missing values are NaN; x, y, z in km."""
        if name not in self.vars:
            raise KeyError(f"{name} is not in the parcel output")
        one = isinstance(times, (int, np.integer))
        if one:
            ta, tb = int(times), int(times) + 1
        else:
            ta, tb, _ = (times or slice(None)).indices(self.nt)
        if ids is None:
            uniq, back = None, None
            runs, ncol = [(0, self.n)], self.n
        else:
            ids = np.asarray(ids, dtype=np.int64).ravel()
            if len(ids) and (ids.min() < 0 or ids.max() >= self.n):
                raise IndexError("parcel index out of range")
            uniq, back = np.unique(ids, return_inverse=True)
            runs, ncol = _id_runs(uniq), len(uniq)
        out = np.full((max(tb - ta, 0), ncol), np.nan, dtype=np.float32)
        col = 0
        for lo, hi in runs:
            want = None if uniq is None else uniq[(uniq >= lo) & (uniq < hi)] - lo
            for p, l0, l1, g0 in self.segments:
                a, b = max(ta, g0), min(tb, g0 + l1 - l0)
                if a >= b:
                    continue
                step = max(1, BLOCK // (4 * (hi - lo)))
                for s in range(a, b, step):
                    e = min(b, s + step)
                    with IO_LOCK, netCDF4.Dataset(p) as d:
                        d.set_auto_mask(False)
                        v = d[name]
                        idx = (slice(s - g0 + l0, e - g0 + l0),) + (0,) * (v.ndim - 2) \
                            + (slice(lo, hi),)
                        blk = np.asarray(v[idx], dtype=np.float32)
                    out[s - ta:e - ta, col:col + (hi - lo if want is None else len(want))] = \
                        blk if want is None else blk[:, want]
            col += hi - lo if want is None else len(want)
        self._clean(out)
        if name in POS:
            out *= np.float32(0.001)
        if back is not None:
            out = out[:, back]
        return out[0] if one else out

    def positions(self, ti):
        """(x, y, z) km of every parcel at time index ti (the last few kept)."""
        ti = int(ti)
        with _lock:
            hit = self._pos.get(ti)
            if hit is not None:
                self._pos.move_to_end(ti)
                return hit
        xyz = tuple(self.read(n, None, ti) for n in POS)
        with _lock:
            self._pos[ti] = xyz
            while len(self._pos) > 2:
                self._pos.popitem(last=False)
        return xyz

    # ------------------------------------------------------------------ lattice
    def lattice(self):
        """The seeding lattice at the first parcel time, or None: dict x0, dx, nx, y0,
        dy, ny, z0, dz, nz (km), parcel index = i + nx (j + ny k).  Cached on disk."""
        if self._lattice is not False:
            return self._lattice
        path = os.path.join(cache_dir(), f"lattice-{self.sig}.json")
        try:
            with open(path, encoding="utf-8") as f:
                self._lattice = json.load(f)["lattice"]
            return self._lattice
        except (OSError, ValueError, KeyError):
            pass
        self._lattice = _detect_lattice(*self.positions(0)) if self.nt else None
        try:
            os.makedirs(cache_dir(), exist_ok=True)
            tmp = temp_name(path)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"lattice": self._lattice}, f)
            os.replace(tmp, path)
        except OSError:
            pass
        return self._lattice

    # ------------------------------------------------------------------ trajectories
    def ready(self, pset, names):
        """Whether the trajectories of `names` are in memory (trajectories is quick)."""
        return all((pset.key, n) in self._traj for n in names)

    def trajectories(self, pset, names=POS, progress=None):
        """{name: (nt, len(pset)) float32} at every parcel time, columns in pset.ids
        order; "@<field>" names are sampled from the 3D output (progress(done, total)
        is told of each 3D time).  Kept in memory (up to ~1 GB) and in the cache
        folder."""
        out = {}
        for name in names:
            key = (pset.key, name)
            with _lock:
                a = self._traj.get(key)
                if a is not None:
                    self._traj.move_to_end(key)
            if a is None and self.computed(name):  # (quick: in memory only)
                a = self._along(pset, name)
                self._remember(key, a)
            if a is None:
                f = grid_field(name)
                if f and not self.has(name):
                    raise KeyError(f"{f} is not a 3D field of this run")
                tag = "grid-" + re.sub(r"[^\w.,-]+", "_", f) + "-" + self._grid_sig() \
                    if f else name
                path = os.path.join(cache_dir(), f"traj-{self.sig}-{pset.key}-{tag}.npy")
                try:
                    a = np.load(path)
                    if a.shape != (self.nt, len(pset)):
                        a = None
                except (OSError, ValueError):
                    a = None
                if a is None:
                    a = self._sample(pset, f, progress) if f else self.read(name, pset.ids)
                    try:
                        os.makedirs(cache_dir(), exist_ok=True)
                        tmp = temp_name(path, ".tmp.npy")
                        np.save(tmp, a)
                        os.replace(tmp, path)
                    except OSError:
                        pass
                self._remember(key, a)
            out[name] = a
        return out

    def _along(self, pset, name):
        """(nt, len(pset)) of a variable computed along the trajectories (ALONG)."""
        tr = self.trajectories(pset, ALONG[name][0])
        if name in VORTICITY:
            return _vorticity(name, (tr[n] for n in ALONG[name][0]))
        a = d_dt(self.times, tr["w"])
        if name == "wres":
            a = a - tr["b"] - tr["vpg"]
        return a.astype(np.float32)

    def _grid_sig(self):
        """The run's 3D files (names, sizes, times written) and times, as a short hash."""
        run = self._run
        return hashlib.sha1(json.dumps(
            [run.path, [float(t) for t in run.times]]
            + [(os.path.basename(p), os.path.getsize(p), int(os.path.getmtime(p)))
               for p in run.files]).encode()).hexdigest()[:12]

    def time_weights(self, times, tol=0.5):
        """{3D time index k: (parcel time indices, weights)}: a parcel time's value is
        the sum over the k it appears under of weight × the field at time k (linear in
        time between the 3D outputs around it).  Parcel times outside them: absent."""
        T = np.asarray(times, dtype=np.float64)
        out = {}
        if not len(T):
            return out
        for i, t in enumerate(self.times):
            if t < T[0] - tol or t > T[-1] + tol:
                continue
            k1 = int(np.clip(np.searchsorted(T, t - tol), 0, len(T) - 1))
            if abs(T[k1] - t) <= tol:
                pairs = ((k1, 1.0),)
            else:
                k0 = k1 - 1
                w = float((t - T[k0]) / (T[k1] - T[k0]))
                pairs = ((k0, 1.0 - w), (k1, w))
            for k, w in pairs:
                ii, ww = out.setdefault(k, ([], []))
                ii.append(i)
                ww.append(w)
        return {k: (np.asarray(ii, np.int64), np.asarray(ww, np.float32))
                for k, (ii, ww) in sorted(out.items())}

    def _sample_points(self, field, k, x, y, z):
        from atmo3d.core.volume3d import point_index, sample_points
        F = self.fields
        run = F.run
        ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
        vals = np.full(x.shape, np.nan, dtype=np.float32)
        if ok.any() and F.fits([field], k):
            vals[ok] = F.at_points(field, k, lambda vol: sample_points(
                run, vol, x[ok], y[ok], z[ok], k))
        elif ok.any():  # (too large for the 3D cache: the columns around them, on a
            # terrain run placed among those columns' own level heights)
            fk, fj, fi = point_index(run, k, x[ok], y[ok], z[ok], parts=True)
            vals[ok] = F.at_levels(field, k, fi, fj, fk)
        return vals

    def selection_values(self, name, ids, ti):
        """Sample only the candidate parcels and outputs bracketing the selection."""
        if name in VORTICITY and self.computed(name):
            return _vorticity(name, (self.read(n, ids, ti) for n in ALONG[name][0]))
        field = grid_field(name)
        if not field:
            return self.read(name, None if len(ids) == self.n else ids, ti)
        if not self.has(name):
            raise KeyError(f"Unavailable 3D field: {field}")
        xyz = [self.read(c, ids, ti) for c in POS]
        values = None
        for k, (indices, weights) in self.time_weights(self.fields.run.times).items():
            for weight in weights[indices == ti]:
                part = weight * self._sample_points(field, k, *xyz)
                values = part if values is None else values + part
        return np.full(len(ids), np.nan) if values is None else values

    def _sample(self, pset, field, progress=None):
        """(nt, len(pset)) of 3D field `field` at the parcels' positions (module doc)."""
        F = self.fields
        run = F.run
        tr = self.trajectories(pset, POS)
        out = np.full((self.nt, len(pset)), np.nan, dtype=np.float32)
        wts = self.time_weights(run.times)
        if not len(pset) or not wts:
            return out
        acc = np.zeros(out.shape, dtype=np.float32)
        seen = np.zeros(self.nt, dtype=bool)

        def at(item):  # (the field at the parcels' positions around 3D output k)
            k, (ii, _) = item
            x, y, z = (tr[c][ii] for c in POS)
            return self._sample_points(field, k, x, y, z)

        # several 3D outputs at once where their volumes are small, added in their order
        width = ahead_width(run, F.read_bytes(field))
        for n, ((k, (ii, ww)), vals) in enumerate(ahead(at, wts.items(), width)):
            acc[ii] += ww[:, None] * vals
            seen[ii] = True
            if progress is not None:
                progress(n + 1, len(wts))
        out[seen] = acc[seen]
        return out

    def _remember(self, key, a):
        with _lock:
            if key not in self._traj:
                self._traj[key] = a
                self._traj_bytes += a.nbytes
            while self._traj_bytes > 1024**3 and len(self._traj) > 1:
                self._traj_bytes -= self._traj.popitem(last=False)[1].nbytes
