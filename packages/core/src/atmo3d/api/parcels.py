"""Native parcel selection and exact-ID histories for Explore."""
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, FiniteFloat, StrictBool, StrictInt

from ..core.run import check_cancelled
from ..core.services import parcels as P

MAX_IDS = 10_000
MAX_SAMPLES = 2_000_000


class Filter(BaseModel):
    var: str
    min: FiniteFloat | None = None
    max: FiniteFloat | None = None


class Pick(BaseModel):
    source: str
    t: StrictInt
    sample: FiniteFloat | None = None
    candidates: list[StrictInt] | None = Field(default=None, min_length=1, max_length=MAX_IDS)
    first: StrictBool = False
    sampling: Literal["stride", "random"] = "stride"
    seed: StrictInt = Field(default=0, ge=0, le=4294967295)
    shape: Literal["disc", "box", "sphere"] = "disc"
    half_y: FiniteFloat = Field(default=5, gt=0)
    center_z: FiniteFloat = 0
    x: FiniteFloat | None = None
    y: FiniteFloat | None = None
    radius: FiniteFloat = Field(gt=0)
    bottom: FiniteFloat
    top: FiniteFloat
    where: list[Filter] = Field(default_factory=list, max_length=8)
    cap: StrictInt = Field(ge=0, le=MAX_IDS)


class History(BaseModel):
    variable: str | None = None
    source: str
    ids: list[StrictInt] = Field(min_length=1, max_length=MAX_IDS)


class Export(History):
    name: str = Field(default="parcels", min_length=1, max_length=64)
    format: Literal["nc", "csv"] = "nc"
    variables: list[str] | None = Field(default=None, max_length=200)  # (None: every output variable)
    until: FiniteFloat | None = None  # (model time, s: parcel times up to it; None: all)
    every: StrictInt = Field(default=1, ge=1, le=100_000)
    overwrite: StrictBool = False


class Save(BaseModel):
    source: str
    ids: list[StrictInt] = Field(min_length=1, max_length=MAX_IDS)
    name: str = Field(min_length=1, max_length=64)
    overwrite: StrictBool = False


class Tendency(History):
    term: str
    anchor: FiniteFloat | None = None


def native(snapshot):
    if not snapshot.info["native_parcels"]:
        raise ValueError("Native parcel output unavailable")
    pf = P.for_run(snapshot.run, snapshot.fields)
    if pf is None or not pf.nt:
        raise ValueError("Parcel output unavailable. Refresh the run.")
    return pf


def history_limit(pf):
    return min(MAX_IDS, MAX_SAMPLES // pf.nt)


def choices(pf):
    names = [n for n in pf.vars if n != "mtime"]
    names.extend(P.derived_choices(pf).values())
    return dict(units={n: pf.units(n) for n in names}, limit=history_limit(pf))


def select(snapshot, pick):
    if pick.bottom > pick.top:
        raise ValueError("Minimum height exceeds maximum")
    pf = native(snapshot)
    times = snapshot.run.times
    when = times[pick.t] if pick.sample is None else pick.sample
    if when < times[pick.t] or (pick.t + 1 < len(times) and when >= times[pick.t + 1]):
        raise ValueError("Parcel time does not match the displayed output")
    ti = 0 if pick.first else pf.index_before(when, tol=0)
    if ti is None:
        raise ValueError("This output precedes the first parcel sample.")
    available = choices(pf)["units"] if pick.where else {}
    for c in pick.where:
        if c.var not in available:
            raise ValueError(f"Parcel variable {c.var} unavailable")
        if c.min is None and c.max is None:
            raise ValueError("Specify at least one filter bound")
        if c.min is not None and c.max is not None and c.min > c.max:
            raise ValueError("Filter minimum exceeds maximum")
    source = None
    if pick.candidates is not None:
        validate_ids(pf, pick.candidates)
        source = P.ParcelSet(pick.candidates)
    # One extra ID detects an oversized "all" selection without returning the entire pool.
    cap = pick.cap or history_limit(pf) + 1
    rule = dict(t=pf.times[ti], sample=pick.sampling, seed=pick.seed,
                z=[pick.bottom, pick.top], cap=cap, where=[c.model_dump() for c in pick.where])
    x, y, r = pick.x, pick.y, pick.radius
    if x is None or y is None:
        if source is None or x is not None or y is not None:
            raise ValueError("Provide both coordinates for a map selection")
    elif pick.shape == "box":
        rule["box"] = [x-r, x+r, y-pick.half_y, y+pick.half_y]
    elif pick.shape == "sphere":
        rule["near"] = [x, y, pick.center_z, r]
    else:
        rule["near"] = [x, y, r]
    selected = P.select(pf, rule, source=source)
    if not len(selected):
        raise ValueError("No parcels matched. Try a wider radius or height range.")
    validate_ids(pf, selected.ids)
    return dict(ids=selected.ids.tolist(), matched=selected.matched, time=float(pf.times[ti]))


def validate_ids(pf, ids):
    limit = history_limit(pf)
    if len(ids) > limit:
        raise ValueError(f"This history supports at most {limit} IDs. Reduce the sample limit.")
    if min(ids) < 0 or max(ids) >= pf.n or len(set(ids)) != len(ids):
        raise ValueError("Invalid parcel IDs for this run")


def history(snapshot, request):
    pf = native(snapshot)
    ids = request.ids
    validate_ids(pf, ids)
    terms = pf.vorticity_terms() if hasattr(pf, "vorticity_terms") else {}
    budget = dict(dwdt="Dw/Dt", b="Buoyancy", vpg="Vertical pressure gradient",
                  wres="Residual") if hasattr(pf, "budget_term") and pf.nt > 1 and pf.has_budget() else {}
    head = dict(source=request.source, ids=ids, times=pf.times.tolist())
    if isinstance(request, Tendency):
        if request.term in budget:
            return head, [("values", pf.budget_term(request.term, ids, request.anchor))]
        if request.term not in terms:
            raise ValueError("Unavailable parcel vorticity tendency")
        values = pf.vorticity_term(request.term, ids, request.anchor)
        return head, [("values", values)]
    available = choices(pf)["units"]
    if request.variable is not None:
        name = request.variable
        if name not in available:
            raise ValueError("Unavailable parcel variable")
        values = pf.read(name, ids) if name in pf.vars else pf.selection_values(name, ids, slice(None))
        return head, [("values", values)]
    names = [k for k in ("x", "y", "z", "w", "zeta", "xi", "eta", "thpert", "z_agl") if k in pf.vars]
    if not all(k in names for k in "xyz"):
        raise ValueError("Missing native parcel coordinates")
    arrays = []
    for k in names:
        check_cancelled()
        arrays.append((k, pf.read(k, ids)))
    x, y, z = (a for _, a in arrays[:3])
    joined = P.joined(x, y, P.period(snapshot.run)) & np.isfinite(z[:-1]) & np.isfinite(z[1:])
    arrays.append(("joined", joined))
    return dict(head, terms=terms, budget=budget, available=available, units={k: pf.units(k) for k in names}), arrays


def save(snapshot, request):
    """Keep the IDs as one of the run's saved parcel sets, which Figures and `atmo3d export
    --parcels` list. FileExistsError when the file is there and not overwrite."""
    import os

    validate_ids(native(snapshot), request.ids)
    path = P.set_path(snapshot.run.path, request.name)
    if os.path.exists(path) and not request.overwrite:
        raise FileExistsError(path)
    return dict(path=P.save_set(snapshot.run.path, P.ParcelSet(request.ids, request.name)))


def export(snapshot, request, cancelled):
    """Write the IDs' trajectories beside the run's saved parcel sets:
    netCDF (time, parcel) or CSV rows. FileExistsError when the file is there and not
    overwrite. Returns export_set's dict(path, format, parcels, times, cancelled)."""
    import os

    pf = native(snapshot)
    validate_ids(pf, request.ids)
    pset = P.ParcelSet(request.ids, request.name)
    names = P.export_names(pf, request.variables)
    last = pf.nt - 1 if request.until is None else pf.index_before(request.until, tol=0)
    if last is None:
        raise ValueError("No parcel times up to the shown output")
    ti = np.arange(0, last + 1, request.every, dtype=np.int64)
    path = P.export_path(snapshot.run.path, pset, "." + request.format)
    if os.path.exists(path) and not request.overwrite:
        raise FileExistsError(path)
    return P.export_set(pf, pset, path, names, ti, cancelled=cancelled)
