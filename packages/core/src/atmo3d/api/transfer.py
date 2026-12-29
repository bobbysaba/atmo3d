"""Transfer the confirmed Explore map to an independent Figures document."""
import math
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat, StrictInt

from ..core.render import same_levels, same_place
from . import levels as surfaces
from .analysis import Analysis
from .parcels import MAX_IDS, validate_ids


class Layer(BaseModel):
    field: str
    k: surfaces.Level


Palette = Literal["viridis", "plasma", "inferno", "magma", "cividis", "turbo", "RdBu_r", "BrBG", "reflectivity"]


class Fill(Layer):
    cmap: Palette | None = None
    lo: FiniteFloat
    hi: FiniteFloat
    log: bool = False


class Overlay(Fill):
    opacity: FiniteFloat = Field(ge=0, le=1)


class Wind(BaseModel):
    ref: FiniteFloat | None = Field(None, gt=0)
    frame: Literal["ground", "grid", "storm"]
    style: Literal["arrows", "barbs", "streamlines"]
    k: surfaces.Level
    vector: str = "wind"
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")  # (None: the Figures default)


class Contour(Layer):
    levels: list[FiniteFloat]
    # The map's look, when it was restyled (absent: the Figures defaults)
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    lw: FiniteFloat | None = Field(None, gt=0, le=10)
    neg_dashed: bool | None = None
    clabel: bool | None = None


class ParcelLayer(BaseModel):
    name: str
    ids: list[StrictInt] = Field(min_length=1, max_length=MAX_IDS)
    selected: FiniteFloat
    sample: FiniteFloat
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")  # (None: by height)


def parcel_layer(p, run, fields, pf, t, time):
    """The Figures layer of parcel set p, by its exact ids, on output t (time, s)."""
    from ..figures import spec as fg

    if pf is None:
        raise ValueError("Native parcel output unavailable")
    validate_ids(pf, p.ids)
    if p.selected not in pf.times or p.sample not in pf.times:
        raise ValueError("Parcel selection or display time unavailable")
    held = pf.index_before(time, tol=0)
    if p.sample < time and (held is None or p.sample != pf.times[held]):
        raise ValueError("Parcel sample precedes the displayed output")
    if t + 1 < len(run.times) and p.sample >= run.times[t + 1]:
        raise ValueError("Parcel sample belongs to a later output")
    cvar = "z_agl" if "z_agl" in pf.vars and pf.units("z_agl") in ("m", "km") else "z"
    layer = fg.layer_defaults("parcels", fields)
    layer.update(name=p.name, ids=list(p.ids), rule=None, interp=False,
                 cvar=cvar, units=pf.units(cvar), cmap="Parcel height",
                 vmin=0, vmax=16000 if pf.units(cvar) == "m" else 16,
                 selection_time=p.selected, parcel_time=p.sample, model_time=time)
    if p.color:
        layer.update(cvar="", units="", color=p.color)
    return layer


class Position(BaseModel):
    x: FiniteFloat
    y: FiniteFloat


class StormTrack(BaseModel):
    """A storm of Explore's Tracking: its fixes by output."""
    name: str = Field("", max_length=80)
    fixes: dict[int, Position] = Field(min_length=1, max_length=20000)

    def of(self, run):
        if not all(0 <= t < len(run.times) for t in self.fixes):
            raise ValueError("The storm track is not of this run's outputs. Refresh the run.")
        return {t: p.model_dump() for t, p in self.fixes.items()}

    def onto(self, run, entry):
        """A figure's run entry follows these fixes, which the figure keeps."""
        from ..figures import spec as fg

        entry.pop("storm", None)
        entry["track"] = "viewer"  # (what 2.x, which does not read the fixes, takes it for)
        fg.freeze(entry, run, self.of(run), self.name)


def need_motion(run, track, t):
    from ..core import track as trk

    motion = track and trk.motion(run, track.of(run)).get(t)
    if not motion or not all(map(math.isfinite, motion)):
        raise ValueError("The storm has no tracked motion at this time. Track it at this output and one beside it first.")
    return motion


def track_needed(view, fields, names, moving):
    """What a view needs its run's track to be in a figure: "track": the view's, as something in it
    follows the storm (moving); "none": none, as Explore draws its fields relative to the storm
    (such as SRH; names: the fields shown) from the grid's own motion, and Figures from the
    track's where there is one (so the view then sends none); "": either."""
    used = [fields[n] for n in names if n in fields]
    moving = moving or any(d.storm == "track" for d in used)
    relative = [d.label for d in used if d.storm and d.storm != "track"]
    if relative and moving:
        raise ValueError(f"Explore draws {relative[0]} relative to the grid's motion, and other parts relative to the "
                         "tracked storm. A figure uses one motion for both: send them separately.")
    if relative:
        view.track = None
        return "none"
    return "track" if moving else ""


class Matching(BaseModel, extra="forbid"):
    alignment: str | None = None
    events: list[StrictInt] | None = None


class Comparison(Matching):
    source: str
    t: StrictInt | None = None
    percent: bool = False
    triptych: bool = False


class Ensemble(Matching):
    id: str
    folders: list[str] = Field(min_length=1)
    stat: Literal["mean", "median", "sd", "min", "max", "iqr", "percentile", "prob", "count"]
    minimum: StrictInt = Field(1, ge=1)
    minimum_percent: FiniteFloat | None = Field(None, gt=0, le=100)
    threshold: FiniteFloat = 0
    above: bool = True
    percentile: FiniteFloat = Field(90, ge=0, le=100)
    radius: FiniteFloat = 0
    minutes: FiniteFloat = 0
    region: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat] | None = None
    subset: str | None = None


class MapTransfer(BaseModel):
    version: Literal[1]
    kind: Literal["map"] = "map"
    source: str
    t: int
    time: FiniteFloat
    box: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
    analysis: Analysis | None = None
    fill: Fill
    overlays: list[Overlay] = Field(default_factory=list, max_length=5)
    wind: Wind | None = None
    winds: list[Wind] = Field(default_factory=list, max_length=3)  # (after the first)
    parcels: ParcelLayer | None = None
    compared: list[ParcelLayer] = Field(default_factory=list, max_length=8)  # (other sets drawn beside it)
    track: StormTrack | None = None
    contour: Contour | None = None
    contours: list[Contour] = Field(default_factory=list, max_length=4)  # (after the first)

    comparison: Comparison | None = None
    ensemble: Ensemble | None = None

    def needs(self, fields):
        return track_needed(self, fields, [x.field for x in (self.fill, *self.overlays, self.contour, *self.contours) if x],
                            any(w and w.frame == "storm" for w in (self.wind, *self.winds)))

    @staticmethod
    def _events(entries, runs, events):
        if events is None:
            return
        if len(events) != len(runs):
            raise ValueError("Choose one event output per run")
        for entry, run, index in zip(entries, runs, events):
            if not 0 <= index < len(run.times):
                raise ValueError("Unavailable event output")
            entry["t0_min"] = float(run.times[index]) / 60

    def _product(self, spec, run, reference, collection):
        from ..figures import spec as fg

        c, e = self.comparison, self.ensemble
        if c and e:
            raise ValueError("Choose either comparison or ensemble")
        product = c or e
        if product.alignment:
            raise ValueError("Figures cannot reproduce storm alignment")
        if self.analysis or self.overlays:
            raise ValueError("Figures cannot combine analysis or overlays with comparisons or ensembles")
        runs, fill = spec["runs"], spec["layers"][0]
        fill["mask_below"] = None  # Negative reflectivity changes are meaningful.
        if c:
            if c.triptych:
                raise ValueError("Figures transfer cannot reproduce a triptych")
            if reference is None or reference.info["source"] != c.source:
                raise ValueError("Select the comparison dataset again")
            other = reference.run
            if c.t is not None and c.events is not None:
                raise ValueError("Choose fixed or event-relative matching")
            runs.append(fg.run_entry(other, ""))
            self._events(runs, [run, other], c.events)
            target = self.time + 60 * (runs[1].get("t0_min", 0) - runs[0].get("t0_min", 0))
            t = c.t if c.t is not None else fg.tindex(other, target)
            if t is None or not 0 <= t < len(other.times):
                raise ValueError("No matching reference output")
            fill["minus"] = dict(run=1, time_s=float(other.times[t]), percent=c.percent,
                                 grid="refuse" if same_place(run, other) else "interp")
            if fill["mode"] == "level" and not same_levels(run, other):
                fill.update(mode="height", level=float(run.z[int(fill["level"])]))  # (as minus_plane)
        else:
            if e.subset:
                raise ValueError("Figures cannot reproduce a member subset")
            if e.region:
                raise ValueError("Figures cannot reproduce regional probability")
            if e.radius:
                raise ValueError("Figures cannot reproduce a probability radius")
            if e.minutes:
                raise ValueError("Figures cannot reproduce a trailing probability window")
            if (collection is None or collection[0] != e.id
                    or [m.run.path for m in collection[1]] != e.folders):
                raise ValueError("Select the ensemble again")
            runs.extend(fg.run_entry(m.run, "") for m in collection[1])
            self._events(runs, [run, *(m.run for m in collection[1])], e.events)
            minimum = math.ceil(len(runs) * e.minimum_percent / 100) if e.minimum_percent else e.minimum
            if minimum > len(runs):
                raise ValueError("Minimum coverage exceeds ensemble size")
            fill["ens"] = dict(stat=e.stat, runs=None, grid="refuse", minimum=minimum,
                               threshold=e.threshold, above=e.above, percentile=e.percentile)

    def document(self, run, fields, pf=None, *, reference=None, collection=None):
        from ..core import userfields, vectors
        from ..core.catalog import FIELD_NAMES
        from ..figures import spec as fg

        if not run.grid:
            raise ValueError("Figures needs data on a grid. Regrid the volumes under Radar sweeps first.")
        if not 0 <= self.t < len(run.times) or self.time != float(run.times[self.t]):
            raise ValueError("The displayed time is unavailable. Refresh the run.")
        x0, x1, y0, y1 = self.box
        if x0 >= x1 or y0 >= y1:
            raise ValueError("Invalid map bounds")
        count = run.nk
        if self.analysis:
            fields, name = self.analysis.bind(fields, self.fill.field)
            if name != self.fill.field:
                raise ValueError("Expression differs from displayed fill")
        if self.needs(fields) == "track":
            need_motion(run, self.track, self.t)
        layers = []
        for item in (self.fill, *self.overlays, self.contour, *self.contours):
            kind = "fill" if isinstance(item, Fill) else "contour"
            if item is None:
                continue
            if item.field not in fields or isinstance(item.k, int) and not 0 <= item.k < count:
                raise ValueError(f"Unavailable {kind} field or model level")
            mode, value = surfaces.split(run, item.k)
            layer = fg.layer_defaults(kind, fields, item.field, value)
            layer["mode"] = mode
            if kind == "fill":
                layer.update(cmap=item.cmap or fields[item.field].cmap, vmin=item.lo, vmax=item.hi,
                             scale="log" if item.log else "linear")
                if item is self.fill and self.analysis and self.analysis.reduce:
                    layer["reduce"] = self.analysis.reduce.model_dump()
                if isinstance(item, Overlay):
                    layer["alpha"] = item.opacity
            else:
                layer.update(levels=", ".join(map(str, item.levels)), lw=1.125)
                layer.update(item.model_dump(include={"color", "lw", "neg_dashed", "clabel"}, exclude_none=True))
            layers.append(layer)

        for wind in (self.wind, *self.winds):
            if wind is None:
                continue
            if (not run.grid or isinstance(wind.k, int) and not 0 <= wind.k < run.nk or wind.k in ("max", "min") or wind.frame not in vectors.frames(run).values()
                    or wind.vector not in vectors.options(fields).values()):
                raise ValueError("Unavailable wind settings")
            mode, value = surfaces.split(run, wind.k)
            if mode == "msl" and run.terrain:
                raise ValueError("Figures draws winds at heights above ground: choose Height AGL")
            layer = fg.layer_defaults("vectors", fields)
            layer.update(vector=wind.vector, frame=wind.frame, style=wind.style, z=float(run.z[value]) if mode == "level" else value)
            if wind.color:
                layer["color"] = wind.color
            if wind.style == "arrows" and (wind.ref is not None or wind.vector != "wind"):
                layer["scale"] = vectors.FIG_SCALE * (wind.ref or vectors.VECTORS[wind.vector].ref)
            layers.append(layer)
        layers += [parcel_layer(p, run, fields, pf, self.t, self.time) for p in (self.parcels, *self.compared) if p]
        spec = fg.default_spec(run, fields, self.t)
        spec.update(rows=1, cols=1, size=[5.0, 4.5], layers=layers,
                    times=[self.t], times_s=[self.time])
        spec["runs"][0]["track"] = ""
        if self.track:
            self.track.onto(run, spec["runs"][0])
        spec["domain"].update(mode="box", box=list(self.box))
        if self.comparison or self.ensemble:
            self._product(spec, run, reference, collection)
        doc = fg.to_doc(spec)
        doc["field_names"] = FIELD_NAMES
        definitions = userfields.record(doc)
        if self.analysis and self.analysis.expr:
            definitions[self.fill.field] = userfields.recorded(fields[self.fill.field].user)
            pending = [self.analysis.expr]
            while pending:
                for n in userfields.compile_expr(pending.pop())[1]:
                    if n in fields.defs and fields[n].user and n not in definitions:
                        definitions[n] = userfields.recorded(fields[n].user)
                        pending.append(fields[n].user["expr"])
        if definitions:
            doc["user_fields"] = definitions
        return doc
