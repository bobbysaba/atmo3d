"""Field catalog (native + derived), display defaults and colormaps."""

import threading
import weakref
from collections import OrderedDict

import numpy as np

from .run import MissingAtTime, check_cancelled
from .columns import (  # noqa: F401  (theirs from here too)
    at_height, bulk_shear, column_levels, column_levels_3d, column_stride, ddz_level,
    ddz_volume, finite_sample, helicity, layer_faces, layer_points, layer_sum, layer_top,
    sounding_wind10, stride_cols, wind_profile)
from .derived import (  # noqa: F401  (theirs from here too)
    CMAPS, CONFIRMED, COSTLY, DERIVED_PREFIX, DERIVS, DIVERGING, EPS, FieldDef, G,
    GROUP_ORDER, Groups, HIDDEN_PREFIX, KAPPA, OTHER_PREFIX, PARCEL, PDECOMP, RD, RV,
    SFC_WIND, STORM, UNVERIFIED, USER_GROUP, USER_PREFIX, WOFS_PERT, _NWS_REF, _columns,
    _make_fields, _sounding_kinematics, deriv_def, deriv_name, deriv_options, group_options,
    hgrad, hgrad_level, horizontal_vorticity, listed, mpl_cmap, palette, show_hidden,
    split_deriv, user_group, zero_window)


def once(fetch):
    """fetch(name), each name fetched once: a derived field asks for its inputs several
    times (θe: prs three times), and each ask of a plane not cached is a read."""
    got = {}

    def f(n):
        if n not in got:
            got[n] = fetch(n)
        return got[n]
    return f


SLAB_CELLS = 2_000_000  # values a slab of levels holds (by_slabs): 8 MB a temporary
SLAB_THREADS = 8  # most threads computing slabs at once
PLANE_COUNT = 40  # most planes a Fields keeps
PLANE_SHARE = 16  # ... within this share (1 / PLANE_SHARE) of the 3D cache's bytes
PLANE_BYTES = 64 * 1024**2  # ... and never under this many
TILE = 8  # columns a side of the boxes Fields.along computes a field with gradients in
PART_BYTES = 1024**3  # most a slab of levels reads at once (a column max of a field
#                       too large for the 3D cache), or an eighth of the cache if less


def slabs(shape):
    """[(k0, k1)] slabs of whole levels of a (nk, ...) volume, about SLAB_CELLS values
    each (at least one level)."""
    per = max(1, SLAB_CELLS // max(1, int(np.prod(shape[1:]))))
    return [(k, min(k + per, shape[0])) for k in range(0, shape[0], per)]


def by_slabs(shape, part, threads=1):
    """float32 (nk, ...) array of `shape`, part(k0, k1) -> its levels k0:k1 written
    slab after slab into the one array: the temporaries of the computation are a
    slab's size, not the volume's (θe: about ten of them), and the slabs are computed
    on up to `threads` threads (numpy releases the GIL on arrays this size)."""
    out = np.empty(shape, dtype=np.float32)
    todo = slabs(shape)
    err = np.geterr()  # (numpy's error state is each thread's own: the caller's here)

    def one(b):
        with np.errstate(**err):
            out[b[0]:b[1]] = part(*b)

    n = min(int(threads), SLAB_THREADS, len(todo))
    if n <= 1:
        for b in todo:
            one(b)
    else:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(n) as ex:
            list(ex.map(one, todo))
    return out


def _batch(d, n, got):
    """The native inputs of field d to read together when its function asks for n: n
    and the inputs listed after it in d.deps not read yet (those before it were not
    asked for: the parcel fields' thermodynamic inputs once the parcel is in the memo)."""
    deps = [m for m in d.deps if not split_deriv(m)[0]]
    if n not in deps:
        return [n]
    return [m for m in deps[deps.index(n):] if m not in got]


_ALL = weakref.WeakSet()  # (every Fields made: sync_all_user)


def sync_all_user():
    """Every open run's Fields binds the user fields again (core.userfields.reload)."""
    for F in list(_ALL):
        F.sync_user()


class Fields:
    def __init__(self, run):
        from .services import pdecomp
        pdecomp.register(run)  # decomposition fields, computable where no file has them
        self.run = run
        self.cat = cat = run.catalog  # (the data type's names: core.catalog)
        # (a run with no grid, a radar's: no dx, dy, and only the pointwise derived
        # fields, whose inputs may be any samples, e.g. a sweep's gates)
        grid = getattr(run, "grid", True)
        self.ctx = dict(dx=getattr(run, "dx", None), dy=getattr(run, "dy", None),
                        umove=run.umove, vmove=run.vmove,
                        kappa=getattr(cat, "kappa", KAPPA), f=getattr(run, "fcor", 0.0))
        self.defs = OrderedDict()
        for name, info in run.vars.items():
            label, units, scale, cmap, vr, div = cat.look(name, info.long_name, info.units)
            group = cat.group(name, info.ndim)
            if name in PDECOMP and getattr(run, "var_times", {}).get(name) == frozenset():
                label += " (computed on request)"  # (no file holds it: pdecomp.register)
            self.defs[name] = FieldDef(name, label, units, group, ndim=info.ndim,
                                       scale=scale, cmap=cmap, vrange=vr, diverging=div,
                                       tier=cat.tier(name, group, run.vars))
        self._builtins = _make_fields(run.vars, cat)
        for d in self._builtins:
            if d.storm and d.storm != "track" and not getattr(run, "storm_relative", True):
                continue  # (no storm motion for this run: see Run.storm_relative)
            if not grid and (not d.pointwise or d.column):
                continue  # (needs a grid: derivatives, columns)
            if d.name in self.defs and d.name in cat.file_first:
                continue  # (the files hold it: theirs is listed)
            self.defs[d.name] = d
        # main fields first, then Other, then hidden: a "first field" fallback
        # (next(iter(F.defs))) is never one the lists leave out
        order = {"main": 0, "other": 1, "hidden": 2}
        self.defs = OrderedDict(sorted(self.defs.items(), key=lambda kv: order[kv[1].tier]))
        self._planes = OrderedDict()
        self._plane_bytes = 0
        self._making = {}  # (plane key -> Event set once the thread making it is done)
        self._lock = threading.Lock()
        self._derivs = {}  # (derivative name -> its FieldDef, built when first asked)
        self._memo = OrderedDict()  # (t, stride) -> costly column fields' shared results
        # user-defined fields (core.userfields): bound now, and again when a figure or
        # session brings definitions of its own (sync_user)
        self.user_off, self._user_key = [], None
        self.sync_user()
        _ALL.add(self)

    # ---- user-defined fields
    def sync_user(self):
        """Bind the user-defined fields in use (userfields.current()) if they changed
        since last time: the ones this run can compute join defs (after the rest), the
        others go to user_off [(definition, why)], after one entry for a fields file or
        package that could not be read (userfields.problems)."""
        from . import userfields
        specs = userfields.current()
        key = tuple(tuple((k, str(d.get(k))) for k in sorted(d)) for d in specs)
        if key == self._user_key:
            return
        if self._user_key is not None:  # (definitions changed: drop what they made)
            self._forget_user({n for n, d in self.defs.items() if d.user is not None}
                              | {d["name"] for d in specs})
        made, off = self.bind_user(specs)
        defs = OrderedDict((n, d) for n, d in self.defs.items() if d.user is None)
        for d in made:
            defs[d.name] = d
        probs = userfields.problems()  # (a file or package that could not be read)
        if probs:
            off.insert(0, (dict(name="", label=userfields.NOT_READ, group=""),
                           "; ".join(probs)))
        self.defs, self.user_off, self._user_key = defs, off, key

    def bind_user(self, specs, mark=True):
        """(FieldDefs, off) of user-field definitions `specs` on this run
        (core.userfields.bind, then what this run lacks: a storm motion, a grid); mark
        False: only a check (the editor's, of text not saved)."""
        from . import userfields
        natives = {n: d for n, d in self.defs.items() if not d.derived and d.user is None}
        made, off = userfields.bind(specs, self.run.vars, self.cat, self._builtins,
                                    scales={n: d.scale for n, d in natives.items()},
                                    ndims={n: d.ndim for n, d in natives.items()},
                                    mark=mark)
        grid = getattr(self.run, "grid", True)
        ok = []
        for d in made:
            if d.storm and not getattr(self.run, "storm_relative", True):
                off.append((d.user, "needs a storm motion, which this run has none"))
            elif not grid and d.column:
                off.append((d.user, "uses layer functions, which need a grid this run "
                                    "lacks"))
            elif not grid and not d.pointwise:
                off.append((d.user, "uses derivatives, which need a grid this run lacks"))
            else:
                ok.append(d)
        return ok, off

    def _forget_user(self, names):
        """Drop every cached plane and volume of user fields `names` and their
        derivatives (their definitions changed: core.userfields.reload)."""
        hit = {n for n in names if n}
        with self._lock:
            for k in [k for k in self._planes if split_deriv(k[0])[1] in hit]:
                self._plane_bytes -= self._planes.pop(k).nbytes
            derivs = [n for n in self._derivs if split_deriv(n)[1] in hit]
            for n in derivs:
                del self._derivs[n]
        forget = getattr(self.run, "forget_fields", None)
        if forget is not None:
            forget(hit | set(derivs))

    def user_task(self):
        """What the series worker needs to bind this run's user fields (it is its own
        process: core.series): their definitions, the natives' scales and ndims."""
        specs = [d.user for d in self.defs.values() if d.user is not None]
        natives = {n: d for n, d in self.defs.items() if not d.derived and d.user is None}
        return dict(defs=specs, scales={n: d.scale for n, d in natives.items()},
                    ndims={n: d.ndim for n, d in natives.items()})

    # ---- catalog helpers
    def __getitem__(self, name):
        d = self.defs.get(name) if isinstance(name, str) else None
        if d is None and isinstance(name, str):
            self.sync_user()  # (a figure's own definitions, taken in since)
            d = self.defs.get(name)
        if d is None:
            d = self._deriv(name)
            if d is None:
                raise KeyError(name)
        return d

    def __contains__(self, name):
        if isinstance(name, str) and name not in self.defs:
            self.sync_user()  # (a figure's own definitions, taken in since)
        return (isinstance(name, str) and name in self.defs) or self._deriv(name) is not None

    def _deriv(self, name):
        """FieldDef of a derivative's name (split_deriv), or None."""
        op, base = split_deriv(name)
        if not op or base not in self.defs:
            return None
        d = self._derivs.get(name)
        if d is None:
            d = deriv_def(op, self.defs[base])
            if d is not None:
                self._derivs[name] = d
        return d

    def groups(self, ndim=None, tracked=False):
        """{group: {label: name}} for grouped lists (group_options).  tracked: also the
        fields that need a tracked storm (FieldDef.storm "track")."""
        self.sync_user()
        return group_options([d for d in self.defs.values() if tracked or d.storm != "track"],
                             ndim, off=self.user_off)

    def tracked(self, name, motion):
        """The storm argument of plane(), take() and volume() for field `name` in a view with
        a tracked `motion`: the motion for a field that needs a track, else None (the
        domain's: a tracked wind layer does not change what the other fields show)."""
        return motion if self[name].storm == "track" else None

    def role(self, r):
        """The field playing role r (core.catalog.ROLES) if this run has it, else None."""
        n = self.cat.name(r)
        return n if n is not None and n in self else None

    def native_deps(self, name):
        d = self[name]
        return list(d.natives) if d.derived else [name]

    # ---- data access
    def _ctx(self, d, storm):
        """Context for a derived field; storm defaults to the domain motion."""
        if not d.storm:
            return self.ctx
        if d.storm == "track" and storm is None:
            raise MissingAtTime(d.name, None, f"{d.label} needs a storm motion at this time: place "
                                              "the storm here and at an output beside it.")
        return dict(self.ctx, storm=tuple(storm) if storm is not None
                    else (self.ctx["umove"], self.ctx["vmove"]))

    def plane(self, name, t, mode="height", value=1.0, storm=None):
        """2D (nj, ni) array of a field.
        mode: 'height' (km AGL), 'msl' (km above sea level: a terrain run's; the same
        as 'height' on a flat run), 'level' (model level index), 'colmax', 'colmin';
        on a radar run 'sweep' (value: the sweep's index): (rays, gates), not (nj, ni).
        storm: ground-relative storm motion (m/s) for storm-relative fields."""
        d = self[name]
        if d.ndim == 2:
            mode, value = "2d", 0
        ctx = self._ctx(d, storm)
        key = (name, t, mode, round(float(value), 4),
               tuple(round(float(x), 3) for x in ctx["storm"]) if d.storm else None,
               column_stride(self.run) if d.costly else None)
        while True:
            with self._lock:
                a = self._planes.get(key)
                if a is not None:
                    self._planes.move_to_end(key)
                    return a
                made = self._making.get(key)
                if made is None:
                    made = self._making[key] = threading.Event()
                    break
            while not made.wait(.05):  # (another thread is making it; if it fails, try here)
                check_cancelled()
        try:
            return self._make_plane(key, d, name, t, mode, value, storm, ctx)
        finally:
            with self._lock:
                del self._making[key]
            made.set()

    def _make_plane(self, key, d, name, t, mode, value, storm, ctx):
        """plane()'s array, computed and kept under `key`."""
        op, base = split_deriv(name)
        if mode in ("colmax", "colmin"):
            a = self._extreme(name, t, mode[3:], storm)
        elif op:
            a = self._deriv_plane(op, base, t, mode, value, storm)
        elif d.column:
            a = self._column(d, t, ctx)
        else:
            got = {}  # (a derived field's native inputs, read together when first asked)

            def fetch(n):
                if split_deriv(n)[0]:  # (a derivative input, e.g. ∂w/∂z)
                    return self.plane(n, t, mode, value, storm)
                if n not in got:
                    got.update(self._native_planes(_batch(d, n, got), t, mode, value))
                return got[n]

            a = d.func(once(fetch), ctx) if d.derived else fetch(name) * d.scale
        # a copy: a slice of a cached volume would keep the whole volume alive
        a = np.array(a, dtype=np.float32)
        with self._lock:
            self._planes[key] = a
            self._plane_bytes += a.nbytes
            limit = max(PLANE_BYTES, getattr(self.run, "cache_bytes", 0) // PLANE_SHARE)
            while len(self._planes) > 1 and (len(self._planes) > PLANE_COUNT
                                             or self._plane_bytes > limit):
                self._plane_bytes -= self._planes.popitem(last=False)[1].nbytes
        return a

    def read_bytes(self, name, mode=None):
        """About the bytes read for a plane of the field (plane's `mode`), or with mode
        None for its volume: what a loop over times sizes its read-ahead by
        (run.ahead_width)."""
        d, run = self[name], self.run
        per = 4 * run.nj * run.ni
        n3 = sum(run.vars[n].ndim == 3 for n in self.native_deps(name) if n in run.vars)
        if d.column:
            levels = len(d.levels(run.z, run.zf)[0])
            if d.costly:
                per //= column_stride(run) ** 2
        elif mode is None or mode in ("colmax", "colmin"):
            levels = run.nk
        else:
            levels = (2 if mode in ("height", "msl") else 1) \
                * (3 if split_deriv(name)[0] == "ddz" else 1)
        return max(per, per * n3 * levels)

    def clear_planes(self):
        """Drop every plane kept."""
        with self._lock:
            self._planes.clear()
            self._plane_bytes = 0

    def _native_planes(self, names, t, mode, value):
        """{name: (nj, ni)} of native fields on one surface (plane's mode, value; mode
        "2d": 2D fields, a 3D one's lowest level), their levels read together."""
        run = self.run
        if mode == "sweep":  # (a radar's: sweep `value` as it is, rays by gates)
            return {n: run.read_sweep(n, t, int(value)) for n in names}
        if mode in ("height", "msl"):
            return run.read_heights(names, t, float(value), "msl" if mode == "msl" else "agl")
        out = {n: run.read_level(n, t) for n in names if run.vars[n].ndim == 2}
        n3 = [n for n in names if n not in out]
        if n3:
            lv = run.read_levels(n3, t, [int(value) if mode == "level" else 0])
            out.update((n, lv[n][0]) for n in n3)
        return out

    def _column(self, d, t, ctx):
        """A column field: its inputs on the levels of its layer only (a costly one on
        every column_stride-th column, each block of columns showing its middle one)."""
        run = self.run
        if run.terrain:  # (each column's own levels: per-column thickness, heights)
            zw = run.heights(t, w=True)
            ks, dz, zk = column_levels_3d(run.heights(t), zw, *d.layer, edges=d.edges)
        else:
            ks, dz = d.levels(run.z, run.zf)
            zk, zw = run.z[ks], run.zf
        c = dict(ctx, dz=dz, zk=zk, top=layer_top(d, run), faces=layer_faces(zw, ks))
        got = {}  # (the inputs' levels, read together when the first is asked for)

        def layers(n, rows=None, cols=None):
            if run.vars[n].ndim == 2:  # (a 2D input, u10: as one level)
                a = run.read_level(n, t)
                return (a if rows is None else a[np.ix_(rows, cols)])[None]
            if n not in got:
                got.update(run.read_levels([m for m in _batch(d, n, got)
                                            if run.vars[m].ndim == 3], t, ks, rows, cols))
            return got[n]

        if not d.costly:
            return d.func(layers, c)
        s = column_stride(run)
        with self._lock:
            memo = self._memo.setdefault((t, s), {})
            self._memo.move_to_end((t, s))
            while len(self._memo) > 4:
                self._memo.popitem(last=False)
        c.update(memo=memo, threads=run.workers)
        if s == 1:
            return d.func(layers, c)
        r0, r1, tj, bj = stride_cols(0, run.nj, run.nj, s)
        c0, c1, ti, bi = stride_cols(0, run.ni, run.ni, s)
        if run.terrain:  # (the heights of the columns computed)
            c.update(dz=dz[:, r0:r1, c0:c1][:, tj][:, :, ti],
                     zk=zk[:, r0:r1, c0:c1][:, tj][:, :, ti],
                     faces=tuple(x[:, r0:r1, c0:c1][:, tj][:, :, ti] for x in c["faces"]))
        a = d.func(lambda n: layers(n, r0 + tj, c0 + ti), c)  # (only those columns)
        return np.asarray(a)[np.ix_(bj, bi)]

    def _deriv_plane(self, op, base, t, mode, value, storm):
        """2D derivative op of field base: horizontal ones of its plane; ∂/∂z on a
        model level from the levels next to it (as np.gradient does on the volume, so
        maps and cross-sections agree), at a height between the two levels' values."""
        if op != "ddz":
            if self.defs[base].ndim == 2:
                mode, value = "2d", 0
            elif self.run.terrain:  # (at constant height: hgrad_level, then to the plane)
                def level(k):
                    return self._hgrad_level(op, base, t, k, storm)
                if mode == "level":
                    return level(int(value))
                return self.run.interp_height(level, t, float(value),
                                              "msl" if mode == "msl" else "agl")
            return hgrad(op, self.plane(base, t, mode, value, storm), self.run.xh,
                         self.run.yh)
        if mode == "level":
            return self._ddz_level(base, t, int(value), storm)
        return self.run.interp_height(lambda k: self._ddz_level(base, t, k, storm), t,
                                      float(value), "msl" if mode == "msl" else "agl")

    def _hgrad_level(self, op, base, t, k, storm):
        """Horizontal derivative op (per m) of field base at constant height, on model
        level k of a terrain run (hgrad_level)."""
        run = self.run
        return hgrad_level(op, self.plane(base, t, "level", k, storm),
                           run.heights(t, "msl")[k], run.xh, run.yh,
                           self._ddz_level(base, t, k, storm))

    def _ddz_level(self, base, t, k, storm):
        """∂/∂z (per m) of field base on model level k (ddz_level)."""
        z = self.run.heights(t) if self.run.terrain else self.run.z  # (each column's)
        return ddz_level(lambda kk: self.plane(base, t, "level", kk, storm), z, k)

    def forget(self, t, names):
        """Drop cached planes at time t of `names` and the fields derived from them
        (after those were recomputed)."""
        names = set(names)
        dep = {n for n, d in self.defs.items() if n in names or names & set(d.natives)}
        dep |= {n for n in list(self._derivs) if split_deriv(n)[1] in dep}
        with self._lock:
            for k in [k for k in self._planes if k[1] == t and k[0] in dep]:
                self._plane_bytes -= self._planes.pop(k).nbytes
            if any(self.defs[n].costly for n in dep if n in self.defs):
                for k in [k for k in self._memo if k[0] == t]:
                    del self._memo[k]
        self.run.forget(dep, t)

    def volume(self, name, t, storm=None):
        """(nk, nj, ni) of a field in its display units (a column field: its plane).
        A derived one or a derivative is computed once and kept in the 3D cache; a
        native with a scale (qv: g/kg) is a scaled copy each call, not kept: where
        only part of it is wanted, use take() or raw()."""
        d = self[name]
        if d.column:  # (2D: its plane)
            return self.plane(name, t, storm=storm)
        if not d.derived:
            vol = self.run.volume(name, t)
            return vol if d.scale == 1.0 else vol * np.float32(d.scale)
        # derived volumes are cached ('~name', '~ddz.w'; '~name@u,v' if storm-relative)
        ctx = self._ctx(d, storm)
        key = f"~{name}" + ("@{:.3f},{:.3f}".format(*ctx["storm"]) if d.storm else "")
        vol = self.run.cached(key, t)
        if vol is None:
            op, base = split_deriv(name)
            vol = (self._deriv_volume(op, base, t, storm) if op
                   else self._derived_volume(d, t, storm, ctx))
            self.run._insert(key, t, vol)
        return vol

    def _threads(self):
        return max(1, int(getattr(self.run, "workers", 1) or 1))

    def _derived_volume(self, d, t, storm, ctx):
        """A derived field's volume, computed in slabs of levels (by_slabs): its
        function works on whole levels (plane() gives it single ones)."""
        self.run.load_volumes(d.natives, t)
        ins = {n: self._input(n, t, storm) for n in d.deps}  # (held: not evicted)
        shape = np.broadcast_shapes(*(v.shape for v in ins.values()))
        if len(shape) != 3:
            return np.asarray(d.func(ins.__getitem__, ctx), dtype=np.float32)
        def levels(n, k0, k1):  # (an input with no levels: as it is)
            v = ins[n]
            return v[k0:k1] if np.ndim(v) == 3 and v.shape[0] == shape[0] else v

        return by_slabs(shape, lambda k0, k1: d.func(
            once(lambda n: levels(n, k0, k1)), ctx), self._threads())

    def _deriv_volume(self, op, base, t, storm):
        """Derivative op of field base as a volume, in slabs of levels: ∂/∂z of a slab
        from the slab and the level below and above it (np.gradient's own values)."""
        b, scale = self.raw(base, t, storm)
        run = self.run
        z = np.asarray(run.heights(t) if run.terrain else run.z)
        nk = b.shape[0]

        def levels(k0, k1):  # (in display units: a slab's copy, not the volume's)
            return b[k0:k1] if scale == 1.0 else b[k0:k1] * scale

        zmsl = np.asarray(run.heights(t, "msl")) if run.terrain and op != "ddz" else None

        def dz(k0, k1):  # (∂/∂z of levels k0:k1, from them and the level beyond each end)
            lo, hi = max(k0 - 1, 0), min(k1 + 1, nk)
            if hi - lo < 2:  # (a single level: no ∂/∂z)
                return np.zeros((k1 - k0,) + b.shape[1:], np.float32)
            return ddz_volume(levels(lo, hi), z[lo:hi])[k0 - lo:k1 - lo]

        def part(k0, k1):
            if op == "ddz":
                return dz(k0, k1)
            if zmsl is not None:  # (terrain: at constant height)
                return hgrad_level(op, levels(k0, k1), zmsl[k0:k1], run.xh, run.yh,
                                   dz(k0, k1))
            return hgrad(op, levels(k0, k1), run.xh, run.yh)

        return by_slabs(b.shape, part, self._threads())

    def raw(self, name, t, storm=None):
        """(volume, scale) of a field: volume * scale is the field in its display
        units.  A native with a scale comes as it was read with its factor (no scaled
        copy of the whole volume); any other field as volume() gives it, scale 1."""
        d = self[name]
        if d.derived or d.column or d.scale == 1.0:
            return self.volume(name, t, storm), np.float32(1.0)
        return self.run.volume(name, t), np.float32(d.scale)

    def take(self, name, t, fn, storm=None):
        """fn(volume) of a field in its display units, for an fn that takes part of
        the volume as it is (a slice, samples, an interpolation, a max or min): the
        part is taken first and then scaled (raw())."""
        vol, scale = self.raw(name, t, storm)
        a = fn(vol)
        return a if scale == 1.0 else a * scale

    def _input(self, n, t, storm):
        """Volume of a derived field's input n: raw native, or a derivative."""
        return self.volume(n, t, storm) if split_deriv(n)[0] else self.run.volume(n, t)

    # ---- parts of a field without its volume: a request too large for the 3D cache
    def fits(self, names, t=None):
        """Whether the volumes behind 3D fields `names` together belong in the 3D
        cache (Run.fits): their native inputs, and each derived field's or
        derivative's own volume.  If not, read parts: crop() / box(), along(),
        at_levels(), and plane()'s column max and min do."""
        run = self.run
        if not hasattr(run, "fits"):
            return True
        natives, more = set(), 0
        for name in dict.fromkeys(names):
            op, base = split_deriv(name)
            d = self[base]
            if d.ndim != 3:
                continue
            natives.update(n for n in (d.natives if d.derived else (base,))
                           if n in run.vars and run.vars[n].ndim == 3)
            more += bool(op) + bool(d.derived)
        if not natives and not more:  # (2D fields only: no volume to fit)
            return True
        return run.fits(run.field_bytes * (len(natives) + more))

    def _halo(self, name):
        """Grid points beyond a part of the grid that 3D field `name` there depends
        on: one for a derivative, one more for a field with gradients of its own."""
        op, base = split_deriv(name)
        d = self[base]
        if d.ndim != 3:
            raise ValueError(f"{name} is not a 3D field")
        return bool(op) + bool(d.derived and not d.pointwise)

    def _region(self, name, t, reg, storm, got):
        """Field `name` in its display units on a part of the grid, from its native
        inputs there: got = {native: raw values}.  reg = (k0, k1, j0, j1, i0, i1), the
        box the values cover ((levels, ny, nx)); None: loose columns ((levels, n)), a
        field without gradients only.  Gradients are one-sided at the box's edges as at
        the grid's: box() and along() read a halo (_halo) and cut it off."""
        run = self.run
        op, base = split_deriv(name)
        if op:
            b = self._region(base, t, reg, storm, got)
            k0, k1, j0, j1, i0, i1 = reg
            if op != "ddz" and run.terrain and b.ndim == 3 and k1 - k0 >= 2:
                a = hgrad_level(op, b, run.heights(t, "msl")[k0:k1, j0:j1, i0:i1],
                                run.xh[i0:i1], run.yh[j0:j1],
                                ddz_volume(b, run.heights(t)[k0:k1, j0:j1, i0:i1]))
            elif op != "ddz":
                a = hgrad(op, b, run.xh[i0:i1], run.yh[j0:j1])
            elif k1 - k0 < 2:  # (a single level: no ∂/∂z)
                a = np.zeros_like(b)
            else:
                a = ddz_volume(b, run.heights(t)[k0:k1, j0:j1, i0:i1] if run.terrain
                               else np.asarray(run.z)[k0:k1])
            return np.asarray(a, dtype=np.float32)
        d = self.defs[name]
        if not d.derived:
            return got[name] if d.scale == 1.0 else got[name] * np.float32(d.scale)
        return np.asarray(d.func(once(
            lambda n: self._region(n, t, reg, storm, got) if split_deriv(n)[0] else got[n]),
            self._ctx(d, storm)), dtype=np.float32)

    def _read_part(self, name, t, ks, rows, cols, points=False):
        """{native: raw values} of field `name`'s native inputs on levels ks at rows
        and columns (Run.read_levels; a 2D input: its plane's part)."""
        run = self.run
        got = {}
        for n in self.native_deps(name):
            if run.vars[n].ndim == 2:
                a = run.read_level(n, t)
                got[n] = a[rows, cols] if points else a[np.ix_(rows, cols)]
                continue
            vol = run.cached(n, t)
            shape = vol.shape if vol is not None else run._vol_shape(n, t)
            if tuple(shape) != (run.nk, run.nj, run.ni):
                raise ValueError(f"{n} is not on the scalar grid")
        n3 = [n for n in self.native_deps(name) if n not in got]
        got.update(run.read_levels(n3, t, ks, rows, cols, points=points))
        return got

    def box(self, name, t, k0, k1, j0, j1, i0, i1, storm=None):
        """float32 (k1 - k0, j1 - j0, i1 - i0): 3D field `name` in its display units on
        levels k0:k1, rows j0:j1, columns i0:i1, the values its volume has there,
        computed from that box of its native inputs (and a halo for gradients): no
        whole volume is read and nothing enters the 3D cache."""
        run = self.run
        h = self._halo(name)
        K0, K1 = max(k0 - h, 0), min(k1 + h, run.nk)
        J0, J1 = max(j0 - h, 0), min(j1 + h, run.nj)
        I0, I1 = max(i0 - h, 0), min(i1 + h, run.ni)
        got = self._read_part(name, t, range(K0, K1), np.arange(J0, J1), np.arange(I0, I1))
        a = np.broadcast_to(self._region(name, t, (K0, K1, J0, J1, I0, I1), storm, got),
                            (K1 - K0, J1 - J0, I1 - I0))
        return np.ascontiguousarray(a[k0 - K0:k1 - K0, j0 - J0:j1 - J0, i0 - I0:i1 - I0],
                                    dtype=np.float32)

    def strided(self, name, t, k0, k1, j0, j1, i0, i1, step=1, storm=None):
        """float32: 3D field `name` in its display units on levels k0:k1, every step-th
        row of j0:j1 and column of i0:i1: its volume's [k0:k1, j0:j1:step, i0:i1:step]
        without the volume (a 3D scene thinned to its stride).  A field without
        gradients reads only those rows and columns; one with gradients is computed
        at full resolution in bands of rows (box()), each thinned as it comes."""
        if step <= 1:
            return self.box(name, t, k0, k1, j0, j1, i0, i1, storm)
        run = self.run
        rows, cols = np.arange(j0, j1, step), np.arange(i0, i1, step)
        shape = (k1 - k0, rows.size, cols.size)
        if not rows.size or not cols.size or k1 <= k0:
            return np.zeros(shape, dtype=np.float32)
        if self._halo(name) == 0:
            got = self._read_part(name, t, range(k0, k1), rows, cols)
            return np.ascontiguousarray(
                np.broadcast_to(self._region(name, t, None, storm, got), shape),
                dtype=np.float32)
        n3 = sum(run.vars[n].ndim == 3 for n in self.native_deps(name))
        per = min(PART_BYTES, run.cache_bytes // 8) \
            // (4 * (k1 - k0 + 2) * (i1 - i0 + 2) * max(1, n3))
        per = max(1, per // step) * step  # (rows a band; whole steps, so they line up)
        out = np.empty(shape, dtype=np.float32)
        for b0 in range(j0, j1, per):
            a = self.box(name, t, k0, k1, b0, min(b0 + per, j1), i0, i1, storm)
            r0 = (b0 - j0) // step
            out[:, r0:r0 + -(-a.shape[1] // step)] = a[:, ::step, ::step]
        return out

    def crop(self, name, t, k0, k1, j0, j1, i0, i1, storm=None):
        """3D field `name` in its display units on levels k0:k1, rows j0:j1, columns
        i0:i1: of its volume where that fits the 3D cache (fits), else box()."""
        if self.fits([name], t):
            return self.take(name, t, lambda v: v[k0:k1, j0:j1, i0:i1], storm)
        return self.box(name, t, k0, k1, j0, j1, i0, i1, storm)

    def along(self, name, t, fi, fj, storm=None, k0=0, k1=None):
        """float32 (k1 - k0, n): the columns of 3D field `name` (display units, levels
        k0:k1) at the n points with fractional grid indices (fj, fi), bilinear between
        the four columns around each (a point off the grid: the edge's), as sampling
        its volume gives, reading only the columns needed: a section or parcels of a
        field too large for the 3D cache (fits).  A field with gradients is computed
        in boxes of TILE columns a side around the points, their halo read too."""
        run = self.run
        ni, nj = run.ni, run.nj
        k1 = run.nk if k1 is None else k1
        fi = np.clip(np.asarray(fi, np.float64).ravel(), 0, ni - 1)
        fj = np.clip(np.asarray(fj, np.float64).ravel(), 0, nj - 1)
        out = np.empty((k1 - k0, fi.size), dtype=np.float32)
        if not out.size:
            return out
        ia = np.minimum(np.floor(fi).astype(np.intp), max(ni - 2, 0))
        ja = np.minimum(np.floor(fj).astype(np.intp), max(nj - 2, 0))
        ib, jb = np.minimum(ia + 1, ni - 1), np.minimum(ja + 1, nj - 1)
        wi, wj = fi - ia, fj - ja

        def mix(c, g=slice(None)):  # (c(j, i) -> the columns of the points g there)
            return (1 - wj[g]) * ((1 - wi[g]) * c(ja[g], ia[g]) + wi[g] * c(ja[g], ib[g])) \
                + wj[g] * ((1 - wi[g]) * c(jb[g], ia[g]) + wi[g] * c(jb[g], ib[g]))

        h = self._halo(name)
        K0, K1 = max(k0 - h, 0), min(k1 + h, run.nk)
        if h == 0:  # (no gradients: the field at the columns around the points)
            flat = np.unique(np.concatenate([ja * ni + ia, ja * ni + ib,
                                             jb * ni + ia, jb * ni + ib]))
            got = self._read_part(name, t, range(K0, K1), flat // ni, flat % ni, True)
            a = np.broadcast_to(self._region(name, t, None, storm, got),
                                (K1 - K0, flat.size))
            out[:] = mix(lambda j, i: a[:, np.searchsorted(flat, j * ni + i)])
            return out
        # the points by tile: each tile's box (and halo) is computed as a small volume
        tile = (ja // TILE) * (ni // TILE + 1) + ia // TILE
        order = np.argsort(tile, kind="stable")
        cuts = np.flatnonzero(np.diff(tile[order])) + 1
        groups = np.split(order, cuts)
        boxes = []
        for g in groups:
            tj, ti = (ja[g[0]] // TILE) * TILE, (ia[g[0]] // TILE) * TILE
            boxes.append((max(tj - h, 0), min(tj + TILE + 1 + h, nj),
                          max(ti - h, 0), min(ti + TILE + 1 + h, ni)))
        cells = [(np.arange(J0, J1)[:, None] * ni + np.arange(I0, I1)).ravel()
                 for J0, J1, I0, I1 in boxes]
        flat = np.unique(np.concatenate(cells))
        got = self._read_part(name, t, range(K0, K1), flat // ni, flat % ni, True)
        for g, (J0, J1, I0, I1), cell in zip(groups, boxes, cells):
            at = np.searchsorted(flat, cell)
            shape = (J1 - J0, I1 - I0)
            part = {n: a[..., at].reshape(a.shape[:-1] + shape) for n, a in got.items()}
            a = np.broadcast_to(self._region(name, t, (K0, K1, J0, J1, I0, I1), storm, part),
                                (K1 - K0,) + shape)[k0 - K0:k1 - K0]
            out[:, g] = mix(lambda j, i: a[:, j - J0, i - I0], g)
        return out

    def at_levels(self, name, t, fi, fj, fk, storm=None):
        """float32 (n,): 3D field `name` at n points with fractional grid indices (fk,
        fj, fi), trilinear as sampling its volume gives, reading only the columns
        around them on the levels they span (along)."""
        run = self.run
        fk = np.clip(np.asarray(fk, np.float64).ravel(), 0, run.nk - 1)
        if not fk.size:
            return np.zeros(0, dtype=np.float32)
        ka = min(int(np.floor(fk.min())), max(run.nk - 2, 0))
        kb = min(int(np.floor(fk.max())) + 2, run.nk)
        cols = self.along(name, t, fi, fj, storm, ka, kb)
        k = np.clip(np.floor(fk).astype(np.intp), ka, max(kb - 2, ka))
        w, n = fk - k, np.arange(fk.size)
        return ((1 - w) * cols[k - ka, n]
                + w * cols[np.minimum(k + 1, kb - 1) - ka, n]).astype(np.float32)

    def _extreme(self, name, t, op, storm):
        """(nj, ni): the max or min (op) over the levels of a 3D field: of its volume
        where that fits the 3D cache; else a native field's is reduced in the reader
        processes (Run.reduce_levels) and any other's slab of levels by slab (box)."""
        f = np.maximum if op == "max" else np.minimum
        if self[name].ndim != 3 or self.fits([name], t):
            return self.take(name, t, lambda v: f.reduce(v, axis=0), storm)
        run, d = self.run, self[name]
        if not d.derived:
            a = run.reduce_levels(name, t, op)
            return a if d.scale == 1.0 else a * np.float32(d.scale)
        n3 = sum(run.vars[n].ndim == 3 for n in self.native_deps(name))
        per = max(1, min(PART_BYTES, run.cache_bytes // 8)
                  // (4 * run.nj * run.ni * max(1, n3)))
        out = None
        for k in range(0, run.nk, per):
            a = f.reduce(self.box(name, t, k, min(k + per, run.nk), 0, run.nj, 0, run.ni,
                                  storm), axis=0)
            out = a if out is None else f(out, a)
        return out

    def at_points(self, name, t, sample, storm=None):
        """Field values at arbitrary points: sample(vol) -> values.  Pointwise derived
        fields are computed from sampled inputs, so no derived volume is built."""
        d = self[name]
        if d.derived and d.pointwise:
            self.run.load_volumes(d.natives, t)
            return np.asarray(d.func(once(lambda n: sample(self.run.volume(n, t))),
                                     self._ctx(d, storm)))
        if d.derived:
            return np.asarray(sample(self.volume(name, t, storm)))
        return np.asarray(sample(self.run.volume(name, t))) * d.scale

    def auto_range(self, name, a):
        d = self[name]
        if d.vrange is not None:
            return d.vrange
        sub = finite_sample(a)
        if sub.size == 0:
            return (0.0, 1.0)
        if d.diverging:
            m = float(np.percentile(np.abs(sub), 99.5)) or 1.0
            return (-m, m)
        lo, hi = np.percentile(sub, [0.5, 99.5])
        if hi <= lo:
            hi = lo + 1.0
        return (float(lo), float(hi))
