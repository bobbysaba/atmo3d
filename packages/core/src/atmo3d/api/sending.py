"""What Explore sends to the Figures Studio: a view as it is shown now, as a panel of its own.

Each view here makes a document of one panel (`document`), as a map's transfer does.  It opens as a new figure, or
`put` moves its panel into the open one: added, or in the place of another.  A sent panel is a
copy: it changes only when the view is sent there again.  A storm track goes along as its fixes
(figures/spec/base.py freeze)."""
import copy
import textwrap
from typing import Annotated, ClassVar, Literal

import numpy as np
from pydantic import BaseModel, Field, FiniteFloat

from ..core import series as ser, thermo, userfields, vectors
from ..core.catalog import FIELD_NAMES
from ..core.render import same_place
from ..core.volume3d import VOLUME
from ..figures import draw as figdraw, spec as fg
from ..figures.kinds import KINDS
from ..figures.edit import docedit as de, starting
from ..figures.spec.docfile import kind_look
from . import levels
from .masks import FillMask
from .regional import Diagnostic
from .sections import Palette, SectionStyle
from .streams import Seeds
from .transfer import MapTransfer, ParcelLayer, StormTrack, need_motion, parcel_layer, track_needed

Line4 = tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
Colour = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class View(BaseModel):
    """A view at output t (its time says that the run still has it there)."""
    moving: ClassVar = True  # (following the storm takes its motion, not only where it is)
    t: int = Field(ge=0)
    time: FiniteFloat
    track: StormTrack | None = None

    def relative(self):
        """(the fields shown, whether something follows the storm or is seen from it)."""
        return [], False

    def needs(self, fields):
        return track_needed(self, fields, *self.relative())

    def start(self, run, fields, kind, **keys):
        """A new figure of one panel of a kind at the view's time, with what the view sets of it."""
        if self.t >= len(run.times) or self.time != float(run.times[self.t]):
            raise ValueError("The displayed time is unavailable. Refresh the run.")
        s = kind_look(fg.default_spec(run, fields, self.t), kind)
        s.update(kind=kind, rows=1, cols=1, layers=[], times=[self.t], times_s=[self.time],
                 time=self.t, time_s=self.time, **keys)
        needs = self.needs(fields)
        if needs == "track" and self.moving:
            need_motion(run, self.track, self.t)
        s["runs"][0]["track"] = ""
        if self.track:
            self.track.onto(run, s["runs"][0])
        s["axes"] = dict(s["axes"], ticklabels="all")
        s["colorbar"] = dict(s["colorbar"], mode="auto")
        return s


def document(s):
    doc = fg.to_doc(s)
    doc["field_names"] = FIELD_NAMES
    made = userfields.record(doc)
    return dict(doc, user_fields=made) if made else doc


def _field(run, fields, name, *, volume=False):
    if name not in fields or volume and fields[name].ndim != 3:
        raise ValueError(f"This run has no {'three-dimensional ' if volume else ''}field {name}.")
    return fields[name]


class Shown(BaseModel):
    """What the drawn section reports of a layer: its range, or its levels."""
    lo: FiniteFloat | None = None
    hi: FiniteFloat | None = None
    levels: list[FiniteFloat] = Field(default_factory=list, max_length=200)


class SectionView(View):
    kind: Literal["section"]
    line: Line4
    field: str
    top: FiniteFloat = Field(gt=0)
    cmap: str
    shown: Shown
    style: SectionStyle = SectionStyle()
    fills: list[Shown] = Field(default_factory=list, max_length=3)
    contours: list[Shown] = Field(default_factory=list, max_length=3)

    def relative(self):
        v = self.style.vectors
        return ([self.field, *(x.field for x in (*self.style.fills, *self.style.contours))],
                bool(v and vectors.VECTORS[v.vector].framed and v.frame == "storm"))

    def document(self, run, fields, pf=None, *, reference=None, collection=None):  # noqa: ARG002
        style = self.style
        _field(run, fields, self.field, volume=True)
        style.check(fields, vectors.frames(run).values())
        if style.mask or any(f.mask for f in style.fills):
            raise ValueError("Figures cannot mask one field by another. Remove the section's masks.")
        if style.bottom:
            raise ValueError("Figures draws sections from the ground up. Remove the section's bottom limit.")
        if len(self.fills) != len(style.fills) or len(self.contours) != len(style.contours):
            raise ValueError("Wait for the section to finish drawing.")
        s = self.start(run, fields, "xsec", size=[7.0, 3.5])

        def fill(name, shown, cmap, log, **more):
            lay = dict(fg.layer_defaults("fill", fields, name), cmap=cmap or fields[name].cmap,
                       scale="log" if log else "linear", **more)
            if shown.lo is not None and shown.hi is not None and shown.lo < shown.hi:
                lay.update(vmin=shown.lo, vmax=shown.hi)
            return lay

        layers = [fill(self.field, self.shown, self.cmap, style.log)]
        if style.minus:
            layers[0].update(minus=self._minus(run, s, reference), mask_below=None, white_first=False)
        layers += [fill(f.field, shown, f.cmap, f.log, alpha=f.opacity) for f, shown in zip(style.fills, self.fills)]
        layers += [dict(fg.layer_defaults("contour", fields, c.field), lw=1.125, color=c.color,
                        levels=", ".join(f"{v:g}" for v in shown.levels))
                   for c, shown in zip(style.contours, self.contours) if shown.levels]
        if style.vectors:
            v = style.vectors
            length = float(np.hypot(self.line[2] - self.line[0], self.line[3] - self.line[1]))
            layers.append(dict(fg.layer_defaults("vectors", fields), vector=v.vector, frame=v.frame, width=0.0015,
                               spacing=round(length / v.across, 3), scale=20.0 * (v.ref or vectors.VECTORS[v.vector].ref)))
        s.update(layers=layers, sections=[fg.section_defaults(orient="ab", pos="fixed", a=list(self.line[:2]),
                                                             b=list(self.line[2:]))])
        s["xsec"] = dict(s["xsec"], ztop=round(self.top, 3))
        return document(s)

    def _minus(self, run, s, reference):
        m = self.style.minus
        if m.source is None:
            if m.t is None or not 0 <= m.t < len(run.times):
                raise ValueError("Choose the output to subtract.")
            return dict(run=None, time_s=float(run.times[m.t]), grid="refuse")
        if reference is None or reference.info["source"] != m.source:
            raise ValueError("Select the comparison dataset again.")
        other = reference.run
        t = m.t if m.t is not None else fg.tindex(other, self.time)
        if t is None or not 0 <= t < len(other.times):
            raise ValueError("No matching comparison output.")
        s["runs"].append(fg.run_entry(other, ""))
        return dict(run=1, time_s=float(other.times[t]), grid="refuse" if same_place(run, other) else "interp")


class Column(BaseModel):
    t: int = Field(ge=0)
    x: FiniteFloat
    y: FiniteFloat
    box: Line4 | None = None


class SoundingsView(View):
    kind: Literal["soundings"]
    points: list[Column] = Field(min_length=1, max_length=4)
    parcel: Literal["sb", "ml", "mu"] = "ml"
    motion: Literal["rm", "lm", "mean", "domain", "track"] = "rm"

    def document(self, run, fields, pf=None, *, reference=None, collection=None):  # noqa: ARG002
        s = self.start(run, fields, "sounding", size=[5.5, 5.5])
        x0, x1, y0, y1 = run.extent
        for n, p in enumerate(self.points):
            if p.t >= len(run.times):
                raise ValueError("A sounding's time is unavailable. Refresh the run.")
            x, y, wide, tall = p.x, p.y, 0.0, 0.0
            if p.box:
                a, b, c, d = p.box
                x, y, wide, tall = (a + b) / 2, (c + d) / 2, b - a, d - c
                if min(wide, tall) < 0:
                    raise ValueError("Invalid sounding area.")
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                raise ValueError("A sounding is outside the grid.")
            whole = p.box and wide >= 0.999 * (x1 - x0) and tall >= 0.999 * (y1 - y0)
            where = dict(kind="mean" if whole else "pt", x=round(x, 4), y=round(y, 4), avg=round(wide, 4))
            if abs(tall - wide) > 1e-3 and not whole:
                where["avg_y"] = round(tall, 4)
            s["soundings"].append(fg.sounding_defaults(0, float(run.times[p.t]), where, n))
        s["skewt"] = dict(s["skewt"], parcel=self.parcel, **self._motion(run))
        s["colorbar"] = dict(s["colorbar"], mode="none")
        return document(s)

    def _motion(self, run):
        """The storm motion of the helicity, typed where Figures has no name for it."""
        if self.motion in ("rm", "lm", "mean"):
            return dict(storm=self.motion)
        each = {need_motion(run, self.track, p.t) if self.motion == "track" else (run.umove, run.vmove)
                for p in self.points}
        if len(each) > 1:
            raise ValueError("A figure's soundings share one storm motion, and the tracked one differs between "
                             "these times. Send them one at a time, or choose another storm motion.")
        u, v = map(float, each.pop())
        turns = set()
        for p in self.points:  # (as Explore: earth-relative on a grid of its own bearing)
            i, j = run.ij(p.x, p.y)
            rot = run.earth_rotation((i, i + 1, j, j + 1))
            turns.add((u, v) if rot is None else tuple(round(float(c), 1) for c in thermo.earth(u, v, rot)))
        u, v = turns.pop()
        return dict(storm="custom", storm_u=round(u, 2), storm_v=round(v, 2))


class Plot(Diagnostic):
    """A plot of Explore's time series and distributions: how it was made, and its values."""
    title: str = Field(max_length=2000)
    what: Literal["series", "profile", "distribution"]
    own: bool = True  # (of the open run alone: no comparison or ensemble)
    values: list[FiniteFloat | None] = Field(default_factory=list, max_length=200000)

    def recipe(self, run, fields):
        """The same as Figures computes it (core/series), or ValueError: why it cannot."""
        d = _field(run, fields, self.field)
        if d.storm and self.follow:
            raise ValueError("its field is relative to the grid's motion, not to the storm it follows")
        if not self.own:
            raise ValueError("it compares runs")
        if self.conditions:
            raise ValueError("it has conditions")
        if self.what != "distribution" and self.statistic in ("below", "above"):
            raise ValueError("it is a percentage of cells")
        r = dict(field=self.field, reduce="pct" if self.statistic == "percentile" else self.statistic, pct=self.threshold)
        if d.ndim == 2:
            r["vmode"] = "2d"
        elif run.terrain and (self.what == "profile" or isinstance(self.level, int)):
            raise ValueError("it is on model levels, which follow the terrain")
        elif self.what == "profile":
            r.update(vmode="layer", z0=float(run.z[0]), z1=float(run.z[-1]))
        else:
            mode, value = levels.split(run, self.level)
            if mode not in ("level", "height"):
                raise ValueError("it is a column's largest or smallest value, or at a height above sea level")
            r.update(vmode="height", z=float(run.z[value]) if mode == "level" else value)
        if self.follow:
            r.update(region="track", radius=self.follow.radius, offset=(0.0, 0.0))
        elif self.box:
            r.update(region="box", box=self.box)
        else:
            r["region"] = "domain"
        if r["region"] != "domain" and not run.grid:
            raise ValueError("this dataset has no horizontal grid")
        if self.what == "distribution":
            return {k: v for k, v in r.items() if k not in ("reduce", "pct")}
        return ser.normalize(r)


class PlotsView(View):
    moving: ClassVar = False
    kind: Literal["plots"]
    plots: list[Plot] = Field(min_length=1, max_length=12)

    def relative(self):
        return [p.field for p in self.plots if not p.follow], any(p.follow for p in self.plots)

    def document(self, run, fields, pf=None, *, reference=None, collection=None):  # noqa: ARG002
        kinds = {p.what for p in self.plots}
        if len(kinds) > 1 or kinds == {"profile"} and len(self.plots) > 1:
            raise ValueError("Send plots of different kinds one at a time.")
        what = kinds.pop()
        follows = [p.follow for p in self.plots if p.follow]
        if follows:  # (the fixes the plots were made with, not today's)
            if any(f.fixes != follows[0].fixes for f in follows):
                raise ValueError("These plots follow different storms. Send them one at a time.")
            self.track = StormTrack(name=self.track.name if self.track else "", fixes={
                t: f.model_dump() for t, f in follows[0].fixes.items()})
        kind = dict(series="line", profile="th", distribution="dist")[what]
        s = self.start(run, fields, kind, size=dict(line=[7.0, 3.5], th=[6.0, 3.5], dist=[5.5, 3.9])[kind])
        entries = []
        for n, p in enumerate(self.plots):
            try:
                recipe = p.recipe(run, fields)
            except ValueError as e:
                if what != "series":
                    raise ValueError(f"Figures cannot make this plot: {e}.") from e
                entries.append(self._values(run, fields, p, n))
                continue
            entries.append(fg.dist_defaults(recipe, 0, self.time, n) if what == "distribution"
                           else dict(fg.series_defaults(fields, recipe, n), runs=[0]))
        if kind == "line":  # (the layout keeps room for a legend wider than its panel)
            for e in entries:
                e["label"] = textwrap.fill(e["label"], 32)
        s["dists" if what == "distribution" else "series"] = entries
        if kind != "th":
            s["colorbar"] = dict(s["colorbar"], mode="none")
        return document(s)

    def _values(self, run, fields, p, n):
        """A series Figures cannot make again: its values, as data of its own."""
        if len(p.values) != len(run.times):
            raise ValueError("This plot's values are not those of the open run's outputs. Compute it again.")
        units = "%" if p.statistic in ("below", "above") else fields[p.field].units
        e = fg.table_defaults(n, p.title, units)
        return dict(e, marker="", table=dict(t=[round(float(t) / 60, 6) for t in run.times], v=p.values))


class Iso(BaseModel):
    field: str
    iso: FiniteFloat
    color: Colour
    opacity: FiniteFloat = Field(ge=0, le=1)
    mask: FillMask | None = None


class Fog(BaseModel):
    field: str
    opacity: FiniteFloat = Field(ge=0, le=1)
    cmap: Palette | None = None
    range: tuple[FiniteFloat, FiniteFloat] | None = None


class Camera(BaseModel):
    """three.js's, in km from the middle of the 3D area, z as stretched."""
    position: tuple[FiniteFloat, FiniteFloat, FiniteFloat]
    target: tuple[FiniteFloat, FiniteFloat, FiniteFloat]


class SceneView(View):
    kind: Literal["scene"]
    box: Line4 | None = None
    ztop: FiniteFloat = Field(15, gt=0, le=40)
    exag: FiniteFloat = Field(1, gt=0, le=20)
    smooth: FiniteFloat = Field(0, ge=0, le=20)
    res: int = Field(0, ge=0, le=64)
    surfaces: list[Iso] = Field(default_factory=list, max_length=6)
    volume: Fog | None = None
    floor: str | None = None
    floor_z: FiniteFloat = 0
    arrows: Literal["ground", "grid", "storm"] | None = None
    arrow_ref: FiniteFloat = Field(20, gt=0)
    stream: Seeds | None = None
    parcels: list[ParcelLayer] = Field(default_factory=list, max_length=9)
    camera: Camera

    def relative(self):
        moving = self.arrows == "storm" or bool(self.stream and self.stream.frame == "storm")
        names = [*(s.field for s in self.surfaces), *([self.volume.field] if self.volume else []),
                 *([self.floor] if self.floor and not moving else [])]  # (the floor is seen as the winds are)
        return names, moving

    def document(self, run, fields, pf=None, *, reference=None, collection=None):  # noqa: ARG002
        if any(s.mask for s in self.surfaces):
            raise ValueError("Figures cannot mask a surface by another field. Remove the surfaces' masks.")
        for name in [*(s.field for s in self.surfaces), *([self.volume.field] if self.volume else [])]:
            _field(run, fields, name, volume=True)
        if self.floor:
            _field(run, fields, self.floor)
        x0, x1, y0, y1 = box = self.box or run.extent
        if x0 >= x1 or y0 >= y1:
            raise ValueError("Invalid 3D area.")
        s = self.start(run, fields, "scene", size=[6.5, 5.2], size_auto=False)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2

        def place(p):
            return [round(p[0] + cx, 4), round(p[1] + cy, 4), round(p[2] / self.exag, 4)]

        z0 = float(run.z[0])
        scene = dict(
            box=list(box), ztop=self.ztop, exag=self.exag, smooth=self.smooth, res=self.res,
            isos=[dict(on=True, var=i.field, val=i.iso, color=i.color, op=i.opacity) for i in self.surfaces],
            vecs=[dict(on=True, q="wind", level=max(z0, 0.0), frame=self.arrows, density=20, ref=self.arrow_ref,
                       color="#000000")] if self.arrows else [],
            parcels=[dict(parcel_layer(p, run, fields, pf, self.t, self.time), lw=1.5) for p in self.parcels],
            camera=dict(position=place(self.camera.position), focal=place(self.camera.target), up=[0.0, 0.0, 1.0],
                        view_angle=45.0))
        if self.stream:
            scene["stream"] = dict(on=True, z=self.stream.z, n=self.stream.n, length=30.0, dir="both", color_by="z",
                                   frame=self.stream.frame, seed_box=list(self.stream.box) if self.stream.box else None)
        if self.floor:
            scene["ground"] = dict(on=True, var=self.floor, z=self.floor_z, range="field")
        if self.volume:
            v = self.volume
            scene["vol"] = dict(VOLUME, on=True, var=v.field, op=v.opacity, cmap=v.cmap or "Field default",
                                **(dict(range="custom", lo=v.range[0], hi=v.range[1]) if v.range else {}))
        s["scene3d"] = fg.scene3d_of(dict(scene3d=scene))
        s["colorbar"] = dict(s["colorbar"], mode="none")
        return document(s)


class SceneNow(BaseModel):
    """Explore's 3D view, sent along with an edit that may add a 3D panel, which starts as it."""
    source: str
    view: SceneView


class ParcelsView(View):
    """The parcels' own variable through time: their mean and spread."""
    kind: Literal["parcels"]
    parcels: list[ParcelLayer] = Field(min_length=1, max_length=9)

    def document(self, run, fields, pf=None, *, reference=None, collection=None):  # noqa: ARG002
        s = self.start(run, fields, "line", size=[7.0, 3.5])
        for n, p in enumerate(self.parcels):
            lay = parcel_layer(p, run, fields, pf, self.t, self.time)
            var = "z_agl" if "z_agl" in pf.vars else "z"
            s["series"].append(fg.parcel_series_defaults(dict(name=p.name, rule=None, ids=lay["ids"], color=p.color), var,
                                                         pf.units(var), 0, n))
        s["colorbar"] = dict(s["colorbar"], mode="none")
        return document(s)


class Sending(BaseModel):
    """A view, and where it goes: a new figure, a panel more in the open one, or panel `to`'s
    place.  rev: the figure's, which `to` is a panel of."""
    source: str
    name: str = Field(max_length=40)  # (the view's in Explore, so the panel can be sent again)
    to: Literal["new", "add"] | int = "new"
    rev: int | None = None
    view: Annotated[MapTransfer | SectionView | SoundingsView | PlotsView | SceneView | ParcelsView,
                    Field(discriminator="kind")]


# ------------------------------------------------------------ into the open figure
# What a view sets of its kind's settings; the rest of a panel's look stays the figure's.
CONTENT = dict(plan=dict(domain=None), xsec=dict(xsec=("ztop",)), scene=dict(scene3d=None),
               sounding=dict(skewt=("parcel", "storm", "storm_u", "storm_v")))


def _content(kind, block):
    """{setting: its value} of what a view sets, of the kind's settings `block`."""
    out = {}
    for key, only in CONTENT.get(kind, {}).items():
        out[key] = {k: v for k, v in (block.get(key) or {}).items() if (k in only if only else k != "look")}
    return out


def _name_runs(doc):
    """Entries of every run name them, so a run added later leaves them as they are."""
    ids = [r["id"] for r in doc["runs"]]
    for lay in [*(doc.get("layers") or {}).values(),
                *(x for p in doc["panels"] for q in (p, *(p.get("insets") or [])) for x in q.get("layers") or [])]:
        if "runs" in lay and lay["runs"] is None and not lay.get("source"):
            lay["runs"] = list(ids)
        for at in (lay, lay.get("over") or {}):
            if isinstance(at.get("ens"), dict) and at["ens"].get("runs") is None:
                at["ens"] = dict(at["ens"], runs=list(ids))


def _run_in(doc, r, needs, apart):
    """The id in doc of a sent figure's run r, added if need be.  needs (track_needed): the run in
    doc must be on r's track, or on none.  apart: r's time zero matters."""
    same = [q for q in doc["runs"] if q["path"] == r["path"]
            and (not apart or float(q.get("t0_min") or 0) == float(r.get("t0_min") or 0))]
    kept = fg.frozen(r)
    for q in same:
        points = (fg.frozen(q) or {}).get("points")
        if not needs or (needs == "none" and not points) or (kept and points == kept["points"]):
            return q["id"]
    _name_runs(doc)
    new = dict(copy.deepcopy(r), id=de.new_run_id(doc))
    if same:
        new["label"] = " · ".join(x for x in (new["label"], kept["name"] if kept else "no track") if x)
    doc["runs"].append(new)
    return new["id"]


def put(doc, piece, cell, needs="", old=None):
    """The one panel of document `piece` into doc: at `cell`, or as panel `old` from now on.
    Returns it."""
    _name_runs(piece)
    src = piece["panels"][0]
    kind, block = src["kind"], piece["kinds"][src["kind"]]
    ids = {r["id"]: _run_in(doc, r, needs, len(piece["runs"]) > 1) for r in piece["runs"]}
    layers = [figdraw.run_ids(lay, lambda v: ids.get(v, v)) for _, lay in figdraw.panel_layers(piece, src)]
    run = ids.get(src.get("run"), src.get("run"))
    want = _content(kind, block)
    if kind not in (doc.get("kinds") or {}):
        de.seed_kind(doc, kind, block, KINDS[kind].labels)
    if old is not None and old["kind"] == kind:  # (the same panel, showing this: its look, title and marks stay)
        p = old
        p.update(run=run, time_s=src.get("time_s"), layers=layers)
    else:
        if old is not None:
            cell = list(old["cell"])
            title = old.get("title") or ""
            de.remove_panel(doc, old["id"])
        p = de.add_panel(doc, kind, cell[:2], layers, run=run, time_s=src.get("time_s"))
        p["cell"] = [*cell[:2], *(cell[2:] or (1, 1))]
        if old is not None:
            p["title"] = title
        present = {KINDS[q["kind"]] for q in doc["panels"]} | {KINDS[k] for k in starting.ADDABLE}
        de.label_places(doc, p, KINDS[kind], present)
    opts = p.setdefault("opts", {})
    now = doc["kinds"][kind]
    for key, vals in want.items():
        mine = {k: v for k, v in (opts.get(key) or {}).items() if k not in vals}
        mine.update({k: v for k, v in vals.items() if (now.get(key) or {}).get(k) != v})
        opts.pop(key, None)
        if mine:
            opts[key] = mine
    if not opts:
        p.pop("opts")
    if kind == "xsec":
        p["section"] = de.add_section(doc, piece["sections"][src["section"]])
    elif kind == "plan" and p.get("section") not in (doc.get("sections") or {}):
        secs = doc.get("sections") or {}
        p["section"] = next(iter(secs)) if secs else de.add_section(doc, next(iter(piece["sections"].values())))
    p["sent"] = src.get("sent", "")
    de.letters_in_order(doc)
    return p
