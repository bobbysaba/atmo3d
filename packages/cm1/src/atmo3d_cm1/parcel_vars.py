"""The variables of parcels (parcels.py): the output's, those computed along the trajectories, and
3D fields sampled at them; their names, choices and changes since a time.

The w budget.  Along a parcel, Dw/Dt = b + vpg + the rest (subgrid mixing, numerical
diffusion), with CM1's parcel buoyancy b and vertical perturbation pressure gradient
acceleration vpg.  Two w terms are computed from the output (ALONG): "dwdt", Dw/Dt
as centred differences of the parcel's w over the parcel times, and "wres", Dw/Dt - b -
vpg.  So they are as good as the parcel cadence resolves w.  since() turns any of them
into its change, or its time integral, from the time the set was chosen: integrated,
Δw = ∫b dt + ∫vpg dt + ∫rest dt.
"""

import threading

import numpy as np

BLOCK = 256 * 1024**2  # bytes read at once
POS = ("x", "y", "z")
GRID = "@"  # parcel variable "@<field>": the run's 3D field sampled along the trajectories
# Relative vorticity only: CM1 reports Coriolis tendencies separately. Each
# tuple holds the operands of a*b + c*d (tilting) or -a*(b+c) (stretching).
VORTICITY = {
    "zetatilt": (("xi", "dwdx", "eta", "dwdy"), "zeta tilting"),
    "zetastretch": (("zeta", "dudx", "dvdy"), "zeta stretching"),
    "xitilt": (("eta", "dudy", "zeta", "dudz"), "xi tilting"),
    "xistretch": (("xi", "dvdy", "dwdz"), "xi stretching"),
    "etatilt": (("xi", "dvdx", "zeta", "dvdz"), "eta tilting"),
    "etastretch": (("eta", "dudx", "dwdz"), "eta stretching"),
}


def _vorticity(name, values):
    if name.endswith("tilt"):
        a, b, c, d = values
        return a * b + c * d
    a, b, c = values
    return -a * (b + c)


# variables computed along the trajectories: name -> (the output's variables they need,
# short label, long name)
ALONG = {
    "dwdt": (("w",), "Dw/Dt", "Dw/Dt along the parcel (d/dt of its w)"),
    "wres": (("w", "b", "vpg"), "Dw/Dt − b − vpg",
             "the rest of the w budget, Dw/Dt − b − vpg (subgrid mixing, numerics)"),
}
ALONG.update({
    name: (deps, label, f"Relative vorticity: {label} along the parcel")
    for name, (deps, label) in VORTICITY.items()
})

BUDGET = ("dwdt", "b", "vpg", "wres")  # (the w budget's terms, as plotted)
BUDGET_NEEDS = ("w", "b", "vpg")
SINCE = {"delta": "change since the set's time", "int": "∫ dt since the set's time"}
_lock = threading.Lock()


def grid_field(name):
    """The 3D field of parcel variable "@<field>", or "" (a variable of the output)."""
    return name[len(GRID):] if isinstance(name, str) and name.startswith(GRID) else ""


def derived_choices(pf):
    return {f"{ALONG[n][1]} ({pf.units(n)})": n for n in VORTICITY if pf.computed(n)}


def var_choices(pf, first=None, keep=""):
    """{group: {label: name}} for a grouped Select of parcel variables: `first`
    ({label: value}) if given, the output's (mtime aside), and the 3D fields sampled at
    the parcels ("@<field>"); `keep` added when pf lacks it (a spec's own)."""
    out = {"": dict(first)} if first else {}
    if pf is None:
        out["Parcel output"] = {}
    else:
        out["Parcel output"] = {f"{n} ({pf.units(n)})" if pf.units(n) else n: n
                                for n in pf.vars if n != "mtime"}
        along = {f"{ALONG[n][1]} ({pf.units(n)})": n
                 for n in ("dwdt", "wres") if pf.computed(n)}
        if along:
            out["w budget (along the parcels)"] = along
        if derived := derived_choices(pf):
            out["Derived fields"] = derived
        grid = pf.grid_names()
        if grid:
            out["3D fields at the parcels"] = grid
    if keep and not any(keep in g.values() for g in out.values()):
        out["Parcel output"][keep] = keep
    return out


def var_label(name):
    """A parcel variable in a legend or colour bar: "w", "thpert at the parcels"."""
    f = grid_field(name)
    if f:
        return f"{f} at the parcels"
    return ALONG[name][1] if name in ALONG else name


def d_dt(times, a):
    """d/dt (per s) of a (nt, ...) along each parcel over the parcel times (centred,
    one-sided at the ends); NaN next to a missing value; all NaN with one time."""
    a = np.asarray(a, dtype=np.float64)
    if len(times) < 2:
        return np.full(a.shape, np.nan)
    return np.gradient(a, np.asarray(times, dtype=np.float64), axis=0)


def ref_index(pf, rule=None):
    """The parcel time index a set's changes are counted from: its rule's time (when it
    was chosen), else the first."""
    t = (rule or {}).get("t")
    return 0 if t is None else pf.nearest(t)


def since(times, a, i0, how):
    """a (nt, ...) as its change since parcel time index i0 ('delta': a - a[i0]) or its
    time integral from there ('int': trapezoids over the parcel times, negative
    before i0); NaN where a parcel was missing on the way from i0."""
    a = np.asarray(a, dtype=np.float64)
    if how == "delta":
        return a - a[i0]
    if how != "int":
        return a
    dt = np.diff(np.asarray(times, dtype=np.float64)).reshape((-1,) + (1,) * (a.ndim - 1))
    # trapezoids, summed outwards from i0: a missing value spoils only the times beyond it
    seg = 0.5 * (a[1:] + a[:-1]) * dt
    out = np.full(a.shape, np.nan)
    out[i0] = np.where(np.isfinite(a[i0]), 0.0, np.nan)
    out[i0 + 1:] = np.cumsum(seg[i0:], axis=0)
    if i0 > 0:
        out[:i0] = -np.cumsum(seg[:i0][::-1], axis=0)[::-1]
    return out
