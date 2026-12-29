"""The Figures Studio's settings: what the inspector shows at a place in the figure, and an edit of
one setting.  Everything is read from the schema (figures/schema) through
figures/edit/places.py; its 27 kinds of control reach the browser as the few it has components
for, with their choices, which can depend on the runs.

A setting is addressed by its place (At) and its row's id, and is checked again when it is written:
the row must be offered there, and the value one its control could give."""
import math
import os
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .. import config
from ..core import track as trk, vectors
from ..core.fields import deriv_options, split_deriv
from ..core.services import parcels as P
from ..figures import choices as C, draw as figdraw, schema as S, spec as fg
from ..figures.click import Part
from ..figures.draw.base import ann_on
from ..figures.runs import _track_path
from ..figures.schema import KEEP, fills, where as W
from ..figures.schema.where import Where
from ..figures.edit import bars, clicked, docedit as de, lines, nodes, places as at_places, starting
from ..figures.sources import centres, parcel_pick, parcel_sets
from ..figures.spec.panels import parse_table, table_text
from ..figures.spec.sections import describe
from ..figures.spec.tables import parse_times, times_text
from ..figures.times import _tlabel
from . import doing

# The values table of a series is doing.values'.
def left_out(row):
    return row.control.kind == "values"


BAR = "bar:"  # (a node of the Studio's own: everything about panel <id>'s colorbar)
SCENE_LISTS = (("isos", "Isosurface"), ("vecs", "Vectors"), ("parcels", "Parcels"))
ENTRIES = dict(sounding="Sounding", th="Series", line="Series", dist="Distribution", profile="Profile",
               joint="Joint distribution", azim="Azimuthal mean", table="Values")  # (what a panel of a kind holds)
# (a section draws no section lines, sectors or boundaries)
LAYER_TYPES = dict(plan=("fill", "contour", "shade", "vectors", "track", "line", "sector", "parcels", "boundaries"),
                   xsec=("fill", "contour", "shade", "vectors", "track", "parcels"))


# Settings of five labels share one section: each says whose it is.
LABELS = {"axes": "Title", "letters": "Letters", "time_label": "Time", "run_label": "Run name", "z_label": "Height"}


def label_of(row):
    block, name = row.block
    if row.section != "Panel labels" or block not in LABELS or name == "on":
        return row.label
    return f"{LABELS[block]}: {row.label[0].lower()}{row.label[1:]}"


class At(BaseModel):
    """A place in the figure (schema/where.py)."""
    level: Literal["figure", "kind", "panel", "inset"]
    kind: str | None = None
    pid: int | None = None
    iid: int | None = None
    item: int | str | None = None
    layer: int | str | None = None
    line: str | None = None  # (a row or column, row:0: every panel of its kind there)

    def where(self, doc):
        """The Where, once what it names is known to be in the figure."""
        w = Where(**self.model_dump(exclude={"line"}))
        p = de.panel_by_id(doc, w.pid) if w.pid is not None else None
        if (w.level in ("panel", "inset") and (p is None or p["kind"] != w.kind)
                or w.level == "inset" and (w.iid is None or de.inset_by_id(p, w.iid) is None)
                or w.level == "kind" and not de.panels_of(doc, w.kind)
                or w.layer is not None and (isinstance(w.layer, int) != (w.level != "kind")
                                            or W.layer_at(doc, w) is None)):
            raise ValueError("That is no longer in the figure.")
        return w

    def spread(self, doc):
        """The places an edit here is written to: its own, or each panel's of the row or column."""
        w = self.where(doc)
        if self.line is None:
            return [w]
        if not _is_line(doc, self.line) or w not in (all_ := at_places.spread(doc, self.line)):
            raise ValueError("That is no longer in the figure.")
        return all_


def _is_line(doc, node):
    try:
        return nodes.is_line(node) and nodes.still_there(doc, node)
    except (ValueError, IndexError):
        return False


class Setting(BaseModel):
    """One setting takes a value."""
    action: Literal["set"]
    at: At
    row: str
    value: Any = None

    def apply(self, doc, studio):
        row, offers, there = S.BY_KEY.get(self.row), Offers(studio, doc), False
        for where in self.at.spread(doc):
            if row is not None and not left_out(row) and bool(row.types) == (where.layer is not None) and \
                    S.offered(row, doc, where, offers.ctx):
                self.write(doc, row, where, offers)
                there = True
        if not there:
            raise ValueError("That setting is not offered here now.")

    def write(self, doc, row, where, offers):
        if _eq(offers.shown(row, offers.now(row, where)), self.value):
            return  # (as it is: also what the runs no longer offer)
        with said(row.label):
            W.write(doc, row, where, offers.typed(row, where, self.value), offers.ctx)
            a = doc["annotations"][where.item] if self.row == "annotations[].show" else None
            if a and a["show"] != "all" and a.get("time_s") is None:  # (drawn at its panel's time, until typed)
                a["time_s"] = next((float(ts) for p in nodes.in_order(doc) if ann_on(a, p["id"])
                                    for _, ts in [starting.moment_of(p)] if ts is not None), None)


class Back(BaseModel):
    """Settings back to what they inherit (at the top: a new figure's)."""
    action: Literal["back"]
    at: At
    rows: list[str] = Field(max_length=200)

    def apply(self, doc, studio):
        for where in self.at.spread(doc):
            for r in (S.BY_KEY.get(i) for i in self.rows):
                if r is not None and r.at(where.level) and not left_out(r):
                    with said(r.label):
                        at_places.back(doc, r, where, studio.fresh(where.kind))


class Do(BaseModel):
    """One of the buttons beside the settings (doing.py)."""
    action: Literal["do"]
    what: str
    at: At
    arg: str | int | None = None

    def apply(self, doc, studio):
        if self.what not in doing.DOES:
            raise ValueError("That cannot be done here.")
        doing.DOES[self.what](doc, studio, self.at.where(doc), self.arg)


class Layers(BaseModel):
    """A layer added on top, moved, copied or removed: a shared one in every panel of its kind, a
    panel's (or an inset's) there alone."""
    action: Literal["layers"]
    at: At
    how: Literal["add", "up", "down", "copy", "remove"]
    type: str | None = None

    def apply(self, doc, studio):
        w = self.at.where(doc)
        holder = None if w.level == "kind" else de.panel_by_id(doc, w.pid)
        if w.level == "inset":
            holder = de.inset_by_id(holder, w.iid)
            if holder.get("layers") is None:
                raise ValueError("This inset shows its panel's layers.")
        if self.how == "add" and w.level == "panel" and self.type == w.kind in ENTRIES:
            new = de.plain(starting.new_entry(studio.here(doc), w.kind))
            (de.add_series if w.kind in starting.SERIES else de.add_own)(holder, new)
            return
        if self.how == "add":
            if w.level == "figure" or w.kind not in ("plan", "xsec") or self.type not in LAYER_TYPES[w.kind]:
                raise ValueError("That layer cannot be added here.")
            lay = _new_layer(studio.fields(doc), self.type)
            if self.type == "parcels":
                lay.update(doing.parcel_source(studio, {x.get("name") for x in (doc.get("layers") or {}).values()}))
            if holder is None:
                de.add_shared(doc, w.kind, lay)
            else:
                de.add_own(holder, lay)
            de.apply_heights(doc, None if holder is None else [de.panel_by_id(doc, w.pid)])
            return
        if w.layer is None:
            raise ValueError("Select a layer.")
        shared = holder is None
        order = de.shared_ids(doc, w.kind) if shared else range(len(figdraw.panel_layers(doc, holder)))
        at = (doc, w.kind if shared else holder, w.layer)
        if self.how == "copy":
            (de.copy_shared if shared else de.copy_in_panel)(*at)
        elif self.how == "remove":
            (de.remove_shared if shared else de.remove_in_panel)(*at)
        else:
            by = -1 if self.how == "up" else 1
            if not 0 <= order.index(w.layer) + by < len(order):
                raise ValueError("The layer is at the end of the list.")
            (de.move_shared if shared else de.move_in_panel)(*at, by)


def _new_layer(F, kind):
    field = None
    if kind in ("fill", "contour", "shade"):
        field = F.role("refl" if kind == "fill" else "w") or next(iter(F.defs))
    return fg.layer_defaults(kind, F, field, 1.0)


class said:
    """What a setting's own code could not do, as a refusal that names it."""

    def __init__(self, label):
        self.label = label

    def __enter__(self):
        return self

    def __exit__(self, kind, e, tb):
        if isinstance(e, (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError)):
            raise ValueError(f"{self.label}: {e}") from e


# ------------------------------------------------------------ what a control offers, and its value
def _pairs(options):
    return [[str(k), v] for k, v in options.items()] if isinstance(options, dict) else \
        [[str(v), v] for v in options or []]


def _plain(v):
    """A value as JSON has it."""
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items() if x is not de.MISSING}
    if hasattr(v, "item"):  # (a numpy number)
        v = v.item()
    return None if v is KEEP or v is de.MISSING or isinstance(v, float) and not math.isfinite(v) else v


class Offers:
    """What controls offer of a figure document and its runs, and their values as
    the browser shows and types them."""

    def __init__(self, studio, doc):
        self.studio, self.doc = studio, doc
        self.F = studio.fields(doc)
        self._pf = KEEP
        run = studio.data.run
        self.ctx = fills.Context(
            fields=self.F, view=tuple(float(v) for v in run.extent) if hasattr(run, "extent") else None,
            pick=self.pick, parcel_units=lambda n: self.pf.units(n) if self.pf is not None and self.pf.has(n) else "",
            times={r["id"]: list(self.times(r["id"]).values()) for r in doc["runs"]}.get,
            shown=studio.shown.get)

    @property
    def pf(self):
        """The open run's parcels (opened only for a setting of theirs)."""
        if self._pf is KEEP:
            try:
                self._pf = P.for_run(self.studio.data.run, self.studio.data.F)
            except Exception:  # noqa: BLE001  (no parcel output that can be read)
                self._pf = None
        return self._pf

    def pick(self, choice):
        src = parcel_pick(choice) if str(choice).startswith("f:") else None
        if src is None:
            raise ValueError("that parcel set could not be read")
        return src

    def run(self, rid):
        r = next((r for r in self.doc["runs"] if r["id"] == rid), None)
        return None if r is None else self.studio.run(r["path"])

    def times(self, rid):
        run = self.run(rid)
        return {} if run is None else {_tlabel(t): float(t) for t in run.times}

    def runs(self):
        names = nodes.run_names(self.doc)
        return {f"{k + 1}. {names[r['id']]}": r["id"] for k, r in enumerate(self.doc["runs"])}

    def run_of(self, where, key=""):
        """The run a place's times are of: the layer's own, its panel's, or the first."""
        lay = W.layer_at(self.doc, where) if where.layer is not None else None
        for rid in (W.dig(lay or {}, key.split(".")) if key else None, (lay or {}).get("run"),
                    W.panel_of(self.doc, where.pid).get("run") if where.pid is not None else None):
            if rid is not None:
                return rid
        return self.doc["runs"][0]["id"]

    def named(self, name, where):
        """A named list's {shown: saved}."""
        if name == "levelmodes":
            return C.TERRAIN_LEVEL_MODES if "zmsl" in self.F else C.LEVEL_MODES
        if name == "vectors":
            return vectors.options(self.F)
        if name == "frames":
            return vectors.frames(self.run(self.run_of(where)))
        if name == "sections":
            return {f"{k + 1}: {s.get('label') or describe(s)}": sid
                    for k, (sid, s) in enumerate((self.doc.get("sections") or {}).items())}
        if name == "centres":
            return centres(self.doc, self.studio.data.run, self.pf)
        types = name.removeprefix("layers:").split(",")
        return {"the first that is on": ""} | {
            f"{n + 1}. {nodes.layer_name(lay, self.F)}": lid
            for n, (lid, lay) in enumerate((self.doc.get("layers") or {}).items()) if lay.get("type") in types}

    def tracks(self, where):
        """[[label, {track, storm}]] of a run's: none, and each storm of each file beside it."""
        r = next((r for r in self.doc["runs"] if r["id"] == where.item), {})
        out = [["None", dict(track="", storm="")]]
        if r.get("track") == "viewer":
            kept = fg.frozen(r)
            out.append([f"{kept['name'] or 'Track'}, from Explore" if kept else "Explore's track (none sent)",
                        dict(track="viewer", storm=trk.storm_name(r.get("storm") or ""))])
        for path in config.track_files(r.get("path") or ""):
            try:
                names = trk.storms(path)
            except Exception:  # noqa: BLE001  (not a track)
                continue
            out += [[os.path.basename(path) + (f" · {s}" if s else ""), dict(track=path, storm=s)]
                    for s in names or [""]]
        return out

    def options(self, row, where):
        """[[shown, saved]] of a control that picks from a list; None: another control."""
        c, k = row.control, row.control.kind
        if k in ("choice", "layer", "multi"):
            return _pairs(self.named(c.options, where) if isinstance(c.options, str) else c.options)
        if k == "cmap":
            return _pairs(C.FIG_CMAPS)
        if k == "panel":
            return _pairs(C.PANEL_CHOICES)
        if k == "track":
            return self.tracks(where)
        if k == "pset":
            sets = parcel_sets(self.studio.data.run, self.pf, {})
            return [[label, v] for label, v in sets.items() if v]
        if k in ("run", "runs"):
            out = _pairs(self.runs())
        elif k == "time":
            of = c.options[3:] if isinstance(c.options, str) and c.options.startswith("of:") else ""
            out = _pairs(self.times(self.run_of(where, of)))
        elif k == "pvar":
            return [["— set colour", ""]] + _pairs(
                {label: v for group in P.var_choices(self.pf).values() for label, v in group.items()})
        else:
            return None
        return [["— " + (c.placeholder.removeprefix("— ") or "none"), None]] + out if c.blank else out

    def shown(self, row, v):
        """A control's value (schema/where.value) as the browser shows it."""
        k = row.control.kind
        if k == "toggle":
            return bool(v)
        if k == "times":
            return times_text(v or [])
        if k == "table":
            return table_text(v, row.control.options or "time") if (v or {}).get("t") else ""
        if k == "box":
            return ", ".join(f"{float(x):g}" for x in v) if v else ""
        if k == "colour":
            return _hex(v) if v else ""
        if k == "track":
            v = v or {}
            track = v.get("track") or ""
            return dict(track=track if track == "viewer" else _track_path(track),
                        storm=trk.storm_name(v.get("storm") or ""))
        return _plain(v)

    def typed(self, row, where, v):
        """What the browser sent, as the control would give it; ValueError: it could not."""
        c, k = row.control, row.control.kind
        options = self.options(row, where)
        if options is not None:
            known = [o[1] for o in options]
            if k not in ("multi", "runs"):
                v = _one(known, v)
                return dict(track=v["track"], storm=v["storm"] or de.MISSING) if k == "track" else v
            if not isinstance(v, list):
                raise ValueError("choose from the list")
            v = [_one(known, x) for x in v]
            return v or None if k == "runs" else v
        if k in ("number", "int"):
            if v is None or v == "":
                if k == "number" and c.blank:
                    return None
                raise ValueError("type a number")
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError("type a number")
            if c.start is not None and v < c.start or c.end is not None and v > c.end:
                raise ValueError(f"{v:g} is outside {'' if c.start is None else format(c.start, 'g')} to "
                                 f"{'' if c.end is None else format(c.end, 'g')}")
            return int(v) if k == "int" else float(v)
        if k == "toggle":
            if not isinstance(v, bool):
                raise ValueError("on or off")
            return v
        if k in ("size", "cell"):
            n = 2 if k == "size" else 4
            if not isinstance(v, list) or len(v) != n or any(
                    isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x <= 200 for x in v) \
                    or k == "size" and min(v) < 0.5 or k == "cell" and (any(x != int(x) for x in v) or min(v[2:]) < 1):
                raise ValueError("width and height, from 0.5 to 200 in" if k == "size" else
                                 "whole numbers from 1")
            return v if k == "size" else [int(x) for x in v]
        if not isinstance(v, str) or len(v) > 100_000:
            raise ValueError("type a text")
        if k == "colour":
            if not v and not c.blank:
                raise ValueError("choose a colour")
            return _hex(v) if v else ""
        if k == "field":
            if v not in self.F or split_deriv(v)[0] and c.options != "deriv":
                raise ValueError(f"no field {v}")
            return v
        if k == "times":
            times, bad = parse_times(v, list(self.times(self.run_of(where)).values()))
            if bad:
                raise ValueError(f"{', '.join(bad)}: not a time")
            return times
        if k == "table":
            return parse_table(v, c.options or "time")[0]
        if k == "box":
            x = [float(n) for n in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", v)]
            if v.strip() and (len(x) != 4 or x[1] <= x[0] or x[3] <= x[2]):
                raise ValueError("type x min, x max, y min, y max")
            return x or None
        return v

    def now(self, row, where):
        try:
            v = W.value(self.doc, row, where, fallback=self.studio.fresh(where.kind))
        except Exception:  # noqa: BLE001  (an odd value saved: shown blank)
            return None
        return None if v is KEEP else v

    def entry(self, row, where):
        """A row as the browser needs it: its control, value, and whether it is set here."""
        c, k = row.control, row.control.kind
        value = self.shown(row, self.now(row, where))
        options = self.options(row, where)
        out = dict(id=row.id, label=label_of(row), help=row.help, value=value, placeholder=c.placeholder,
                   kind="multi" if k in ("multi", "runs") else "choice" if options is not None else
                   {"longtext": "longtext", "table": "longtext", "code": "longtext"}.get(k, k if k in (
                       "number", "int", "toggle", "colour", "field", "size", "cell") else "text"),
                   own=W.own(self.doc, row, where) or
                   at_places.differs_from_new(self.doc, row, where, self.studio.fresh(where.kind)))
        if options is not None:
            if out["kind"] == "choice" and not any(_eq(o[1], value) for o in options):
                options.append([f"{_word(value)} (this figure's)", value])
            out["options"] = options
        if c.blank:
            out["blank"] = True
        for key in ("start", "end", "step"):
            if getattr(c, key) is not None:
                out[key] = getattr(c, key)
        if k == "field" and c.options == "deriv":
            base = split_deriv(value or "")[1]
            out["derivs"] = _pairs(deriv_options(self.F[base])) if base in self.F else []
        return out


def _hex(v):
    from matplotlib.colors import is_color_like, to_hex
    if not is_color_like(v):
        raise ValueError("choose a colour")
    return to_hex(v)


def _word(v):
    if isinstance(v, dict):
        return " · ".join(str(x) for x in (os.path.basename(v.get("track") or ""), v.get("storm")) if x) or "None"
    return "none" if v in (None, "") else str(v)


def _eq(a, b):
    """Whether an option is what the browser sent (JSON has no tuples; True is not 1)."""
    return (list(a) if isinstance(a, tuple) else a) == b and isinstance(a, bool) == isinstance(b, bool)


def _one(known, v):
    """The option v is."""
    for o in known:
        if _eq(o, v):
            return o
    raise ValueError("choose from the list")


# ------------------------------------------------------------ what is shown at a place
def _group(key, title, where, rows, **more):
    return dict(key=key, title=title, where=where, rows=rows, **more)


def _layer_groups(doc, F, where):
    """The layers drawn at a place, each a group: all panels' of a kind, a panel's, an inset's."""
    if where.level == "kind":
        ids = de.shared_ids(doc, where.kind)
        out = []
        for n, lid in enumerate(ids):
            w = Where("kind", where.kind, layer=lid)
            differ = [nodes.letters(doc)[i] for i in de.differing(doc, lid, where.kind)]
            others = [nodes.letters(doc)[p["id"]] for p in de.other_kinds_with(doc, where.kind, lid)]
            said = [f"Panel{'s' * (len(differ) > 1)} {', '.join(differ)} set some of this alone."] * bool(differ) + \
                [f"Also drawn in {', '.join(others)}, which change too."] * bool(others)
            out.append(_group(f"s:{lid}", _title(n, doc["layers"][lid], F), w, at_places.rows_at(doc, w),
                              note=" ".join(said), list=True))
        if where.kind not in ("plan", "xsec", "scene"):  # (soundings, series...: each panel has its own)
            for p in de.panels_of(doc, where.kind):
                out += [dict(g, title=f"{nodes.letters(doc)[p['id']]} · {g['title']}")
                        for g in _layer_groups(doc, F, Where("panel", where.kind, p["id"]))]
        return out
    holder = de.panel_by_id(doc, where.pid)
    if where.level == "inset":
        holder = de.inset_by_id(holder, where.iid)
        if holder.get("layers") is None:
            return []
    out = []
    for j, (ref, lay) in enumerate(figdraw.panel_layers(doc, holder)):
        w = Where(where.level, where.kind, where.pid, where.iid, layer=j)
        key = f"p:{where.pid}:{j}" if where.level == "panel" else f"i:{where.iid}:{j}"
        out.append(_group(key, _title(j, lay, F), w, at_places.rows_at(doc, w), list=True,
                          note="Shared: what is set here stays in this panel." if ref else ""))
    return out


def _title(n, lay, F):
    return f"{n + 1}. {nodes.layer_name(lay, F)}" + ("" if lay.get("on", True) else " (off)")


def _groups(doc, F, where, tool):
    """The groups of settings of a tool at a place."""
    level, kind, pid = where.level, where.kind, where.pid
    out = []
    if tool in ("layout", "look", "marks") or tool == "layers" and kind == "scene":
        w = Where("panel", kind, pid) if level == "inset" and tool == "marks" else where
        rows = at_places.rows_for(doc, w, tool)
        if tool == "layers" and level != "inset":
            for name, word in SCENE_LISTS:
                for n, item in enumerate(de.scene_block(doc, pid)[name]):
                    at = Where(level, kind, pid, item=n)
                    what = item.get("var") or item.get("q") or item.get("name")
                    out.append(_group(f"scene:{pid}:{name}:{n}", f"{word} {n + 1}: {what}", at,
                                      at_places.rows_at(doc, at, f"scene:{name}")))
        if rows:
            out.append(_group(tool, "", w, rows))
    elif tool == "layers":
        kinds = dict.fromkeys(p["kind"] for p in nodes.in_order(doc)) if level == "figure" else ()
        for k in kinds:
            out += [dict(g, key=f"{k}/{g['key']}", title=(f"{k} · " if len(kinds) > 1 else "") + g["title"])
                    for g in _groups(doc, F, Where("kind", k), "layers")]
        if level != "figure":
            out += _layer_groups(doc, F, where)
            out += _sections(doc, where)
    if tool == "marks" and level != "kind":
        for n, a in enumerate(doc.get("annotations") or []):
            if pid is None or ann_on(a, pid):
                w = Where("figure", item=n)
                out.append(_group(f"ann:{n}", f"{n + 1}. {at_places.ann_name(a)}", w,
                                  at_places.rows_at(doc, w, "annotation")))
    elif tool == "times":
        for p in nodes.in_order(doc):
            if (pid is None or p["id"] == pid) and (kind is None or p["kind"] == kind):
                w = Where("panel", p["kind"], p["id"])
                rows = [r for r in at_places.rows_for(doc, w, "times") if pid is not None or r.key in at_places.TIMES_KEYS]
                if rows:
                    out.append(_group(f"t:{p['id']}", f"Panel {nodes.letters(doc)[p['id']]}", w, rows))
        if level == "kind":
            rows = [r for r in at_places.rows_for(doc, where, "times") if r.key not in at_places.TIMES_KEYS]
            out += [_group("times", "", where, rows)] if rows else []
    elif tool == "runs" and level == "figure":
        names = nodes.run_names(doc)
        for k, r in enumerate(doc["runs"]):
            w = Where("figure", item=r["id"])
            out.append(_group(f"run:{r['id']}", f"{k + 1}. {names[r['id']]}", w,
                              at_places.rows_at(doc, w, "run"), note=r["path"]))
    return out


def _sections(doc, where):
    """The lines of the cross-sections: a panel's own, or all of the figure's."""
    secs = doc.get("sections") or {}
    if where.level == "panel" and where.kind == "xsec":
        shown = [de.panel_by_id(doc, where.pid).get("section")]
    elif where.level == "kind" and where.kind == at_places.section_kind(doc):
        shown = list(secs)
    else:
        shown = []
    names, out = nodes.letters(doc), []
    for k, (sid, s) in enumerate(secs.items()):
        if sid in shown:
            w = Where("kind", where.kind, item=sid)
            using = [names[p["id"]] for p in de.section_panels(doc, sid)]
            out.append(_group(f"sec:{sid}", f"Section {k + 1}: {s.get('label') or describe(s)}", w,
                              at_places.rows_at(doc, w, "section"),
                              note=f"Shown by {', '.join(using)}: a change reaches them all." if using else ""))
    return out


def bar_place(doc, pid):
    """Where the colours of panel pid's colorbar are set."""
    members = bars.bar_of(doc, pid)["members"]
    first = de.panel_by_id(doc, members[0])
    lays = [figdraw.panel_layers(doc, p)[bars.place(doc, p)][0] for p in (de.panel_by_id(doc, i) for i in members)]
    ref = lays[0]
    everywhere = {p["id"] for p in doc["panels"] if ref and de.draws(doc, p, ref)}
    if ref and set(lays) == {ref} and everywhere == set(members) and \
            not any(set(keys) & set(bars.COLOUR_KEYS) for keys in de.differing(doc, ref, first["kind"]).values()):
        return Where("kind", first["kind"], layer=ref)  # (the bar's alone: set where it is shared)
    return Where("panel", first["kind"], first["id"], layer=bars.place(doc, first))


def _bar_groups(doc, F, pid):
    """Everything about panel pid's colorbar in one place: (the groups, what it says)."""
    bar = bars.bar_of(doc, pid)
    if bar is None:
        raise ValueError("This panel has no colorbar now.")
    names, members = nodes.letters(doc), bar["members"]
    first = de.panel_by_id(doc, members[0])
    w = bar_place(doc, pid)
    own = Where("panel", first["kind"], first["id"])
    lay = W.layer_at(doc, w)
    out = [_group("bar:colours", f"Colours: {nodes.layer_name(lay, F)}", w,
                  [r for r in at_places.rows_at(doc, w) if r.section == "Colours" or r.key in ("layer.field", "layer.mask_below")]),
           _group("bar:label", "Label, ticks and sharing", own,
                  [r for r in at_places.rows_at(doc, own) if r.key.startswith("panels[].colorbar.")]),
           _group("bar:all", "Every colorbar of the figure", Where(),
                  [r for r in at_places.rows_at(doc, Where()) if r.key.startswith("look.colorbar.")])]
    letters = [names[i] for i in members]
    if len(members) == 1:
        return out, f"The colorbar of panel {letters[0]}"
    return out, f"The colorbar panels {', '.join(letters[:-1])} and {letters[-1]} share" + (
        "" if bar["follows"] else f"; its colours are panel {letters[0]}'s")


def _has_bar(doc, pid):
    try:
        return bars.bar_of(doc, pid) is not None
    except Exception:  # noqa: BLE001  (a figure that can't be drawn yet)
        return False


def inspect(studio, node, tool="", part="", row=""):
    """The inspector at node (figures/edit/nodes.py, or bar:<panel id>) and its tab `tool`; with
    part (what a click found in the picture) or row, at the setting it opens."""
    doc, focus, fold = studio.doc, row, None
    F = studio.fields(doc)
    if part:
        pid = int(node.partition(":")[2]) if node.startswith("panel:") else None
        t = clicked.target(doc, Part((), pid, part)) if part != "colorbar" else None
        if t is not None:
            tool, focus = at_places.tool_of(t.row) or tool, t.row.id
            node, fold = at_places.node_of(doc, t.where, at_places.part_of(t.row))
    if node.startswith(BAR):
        pid = int(node.removeprefix(BAR))
        if not _has_bar(doc, pid):
            node = f"panel:{pid}"
    try:
        there = nodes.still_there(doc, node.replace(BAR, "panel:"))
    except (ValueError, IndexError):
        there = False
    if not there or node == nodes.RUNS:
        tool, node = "runs" if node == nodes.RUNS else tool, nodes.FIGURE
    low = node.replace(BAR, "panel:") if node.startswith(BAR) else node
    where = at_places.where_of(doc, low)
    if where.layer is not None:
        tool, fold = tool or "layers", fold or f"p:{where.pid}:{where.layer}"
        low = node = f"panel:{where.pid}"
        where = at_places.where_of(doc, node)
    ladder = [list(x) for x in at_places.ladder(doc, low)]
    if low == f"panel:{where.pid}":  # (its row and column, where there is more in them)
        r, c = de.panel_by_id(doc, where.pid)["cell"][:2]
        for n in (f"col:{c}", f"row:{r}"):
            ids = lines.members(doc, n)
            if where.pid in ids and len(ids) > 1:
                ladder.insert(-1, [lines.name(n), n])
    if where.pid is not None and _has_bar(doc, where.pid):
        ladder.append(["Colorbar", f"{BAR}{where.pid}"])
    offers = Offers(studio, doc)
    out = dict(rev=studio.rev, node=node, ladder=ladder, focus=focus, fold=fold, tabs=[], tool="")
    if node.startswith(BAR):
        groups, out["scope"] = _bar_groups(doc, F, where.pid)
    else:
        line = nodes.is_line(node)
        made = {key: _groups(doc, F, where, key) for key in (("layout", "look", "times") if line else at_places.TITLES)}
        tabs = [key for key, groups in made.items() if groups or key == "layers" and where.kind in ("plan", "xsec", *ENTRIES)]
        tool = tool if tool in tabs else "look" if "look" in tabs else tabs[0]
        out.update(tabs=[[key, at_places.TITLES[key]] for key in tabs], tool=tool, scope=nodes.scope(doc, node))
        groups = made[tool]
        if tool == "layers" and where.level != "figure" and where.kind in ("plan", "xsec"):
            own = where.level != "inset" or \
                de.inset_by_id(de.panel_by_id(doc, where.pid), where.iid).get("layers") is not None
            sets = P.list_sets(studio.data.run.path)
            out["add"] = [[C.TYPE_LABEL[t], t] for t in LAYER_TYPES[where.kind] if own and (t != "parcels" or sets) and (
                t != "boundaries" or getattr(studio.data.run, "geo", None) is not None)]
            if where.level == "inset":
                out["own_layers"] = own
            if not own:
                out["scope"] += ". It shows its panel's layers"
        elif tool == "layers" and where.level == "panel" and where.kind in ENTRIES:
            out["add"] = [[ENTRIES[where.kind], where.kind]]
        if line:  # (each panel's place is its own)
            groups = [dict(g, rows=[r for r in g["rows"] if r.key != "panels[].cell"], line=node) for g in groups]
        else:
            out["does"] = doing.tab(studio, doc, where, tool)
            groups = [dict(g, does=doing.beside(studio, doc, g), values=_has_values(doc, g["where"])) for g in groups]
            if tool == "layout" and where.level == "figure":
                out["fill"] = doing.filling(studio, doc)
    out["where"] = vars(where)
    out["groups"] = [_shown(offers, g) for g in groups]
    if any(r["kind"] == "field" for g in out["groups"] for s in g["sections"] for r in s["rows"]):
        out["fields"] = studio.field_list(doc)
    return out


def _has_values(doc, w):
    """Whether the layer at w is a line whose values can be changed (doing.values)."""
    lay = W.layer_at(doc, w) if w.level == "panel" and w.layer is not None and w.kind in ("line", "profile") else None
    return lay is not None and not fg.is_table(lay) and not fg.is_parcels(lay)


def _shown(offers, group):
    """A group with its rows offered now, by section."""
    where, sections, line = group["where"], {}, group.pop("line", None)
    for r in group.pop("rows"):
        if left_out(r):
            continue
        if S.offered(r, offers.doc, where, offers.ctx):
            sections.setdefault(r.section, []).append(offers.entry(r, where))
    return dict(group, where=dict(vars(where), line=line), sections=[dict(title=t, rows=rows) for t, rows in sections.items()])


def shown_rows(studio, rows):
    """Rows of the figure's own as sections (the Export dialog's)."""
    return _shown(Offers(studio, studio.doc), _group("", "", Where(), rows))["sections"]


def find(studio, words, node):
    """The settings with every word, best first, each at its place nearest node."""
    doc, now = studio.doc, at_places.where_of(studio.doc, node.replace(BAR, "panel:"))
    out = []
    for r, at in at_places.hits(doc, words):
        if left_out(r):
            continue
        w = min(at, key=lambda w: (w != now, now.pid is None or w.pid != now.pid,
                                   (w.level, w.kind) != ("kind", now.kind)))
        to, fold = at_places.node_of(doc, w, at_places.part_of(r))
        out.append(dict(label=label_of(r), section=r.section, place=at_places.place_words(doc, w), row=r.id,
                        node=to, tool=at_places.tool_of(r) or "export", fold=fold))
        if len(out) == 30:
            break
    return out
