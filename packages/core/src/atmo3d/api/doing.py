"""What the figure editor does that is not a setting: runs added and removed, sections, which panels
draw a layer, a look copied, 3D items, entries of your own, titles, sizes, the panels filled in one
go, and the values of a line changed by hand.  Each is figures/edit's code (docedit.py).

The inspector sends the buttons there are at a place (`tab`, `beside`), each with the edit it makes,
so the page only draws them."""
import math
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field, FiniteFloat

from ..core import track as trk
from ..core.services import parcels as P
from ..figures import choices as C, draw as figdraw, spec as fg
from ..figures.scene import ISO_MAX, PAR_MAX, VEC_MAX, next_iso, next_vec
from ..figures.schema import where as W
from ..figures.edit import bars, docedit as de, filling as grid_filling, lines, nodes, places as at_places, starting
from ..figures.sources import parcel_pick
from ..figures.spec.sections import section_defaults
from ..figures.times import _heights, _nearest_t

SCENE = dict(isos=("Isosurface", ISO_MAX), vecs=("Vectors", VEC_MAX), parcels=("Parcels", PAR_MAX))
NO_SETS = "This run has no saved parcel sets: save one in Explore's Parcels first."


def parcel_source(studio, have=()):
    """The run's first saved parcel set not among the names `have` (all there: the first)."""
    out = [src for path in P.list_sets(studio.data.run.path)
           if (src := parcel_pick("f:" + path)) is not None]
    if not out:
        raise ValueError(NO_SETS)
    return next((s for s in out if s["name"] not in have), out[0])


def _parcels(studio):
    pf = P.for_run(studio.data.run, studio.data.F)
    if pf is None:
        raise ValueError("This run has no parcels.")
    return pf


def _run(doc, rid):
    r = next((r for r in doc["runs"] if r["id"] == rid), None)
    if r is None:
        raise ValueError("That run is no longer in the figure.")
    return r


def _section(doc, sid):
    if sid not in (doc.get("sections") or {}):
        raise ValueError("That section is no longer in the figure.")
    return sid


def _panel(doc, w):
    p = de.panel_by_id(doc, w.pid) if w.pid is not None else None
    if p is None:
        raise ValueError("Select a panel.")
    return p


def _look(doc):
    return lambda w: at_places.rows_for(doc, w, "look")


# ------------------------------------------------------------ runs
def run_add(doc, studio, w, path):  # noqa: ARG001
    if not isinstance(path, str) or not path:
        raise ValueError("Choose a run.")
    try:
        run = studio.data.open_run(path)[0]
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"Could not open {path}: {e}") from e
    if any(r["path"] == run.path for r in doc["runs"]):
        raise ValueError("That run is in the figure already.")
    entry = dict(fg.run_entry(run), id=de.new_run_id(doc),
                 color=figdraw.RUN_COLORS[len(doc["runs"]) % len(figdraw.RUN_COLORS)])
    if entry["track"] == "viewer":  # (its own file's, or none: Explore's is of the run open there)
        entry["track"] = ""
    storm = next((r["storm"] for r in doc["runs"] if r.get("storm")), "")
    try:  # (a storm is the same storm in every member by its name)
        if storm and entry["track"] and storm in trk.storms(entry["track"]):
            entry["storm"] = storm
    except Exception:  # noqa: BLE001  (not a track file with names)
        pass
    if _by_output(doc):
        entry["outputs_s"] = [float(t) for t in run.times]
    doc["runs"].append(entry)


def run_remove(doc, studio, w, _):  # noqa: ARG001
    rid = _run(doc, w.item)["id"]
    if len(doc["runs"]) < 2 or len(de.panels_of_run(doc, rid)) == len(doc["panels"]):
        raise ValueError("Every panel is of this run: add another run, or panels of one, first.")
    de.remove_run(doc, rid)


def _by_output(doc):
    return any(r.get("outputs_s") for r in doc["runs"])


def run_line_up(doc, studio, w, how):  # noqa: ARG001
    style = doc.setdefault("style", {})
    style.pop("time_match", None)
    for r in doc["runs"]:
        r.pop("outputs_s", None)
    if how == "output":
        style["time_match"] = "output"
        for r in doc["runs"]:
            run = studio.run(r["path"])
            if run is None:
                raise ValueError(f"Could not open {r['path']}.")
            r["outputs_s"] = [float(t) for t in run.times]


# ------------------------------------------------------------ layers
def _shared(doc, w):
    if w.level != "kind" or w.layer not in (doc.get("layers") or {}):
        raise ValueError("That is no longer a shared layer.")
    return w.layer


def in_panel(doc, studio, w, pid):  # noqa: ARG001
    lid, p = _shared(doc, w), de.panel_by_id(doc, pid)
    if p is None or p["kind"] != w.kind:
        raise ValueError("That panel is no longer in the figure.")
    de.in_panel(doc, p, lid, not de.draws(doc, p, lid))


def split_shared(doc, studio, w, _):  # noqa: ARG001
    de.split_shared(doc, w.kind, _shared(doc, w))


def clear_shared(doc, studio, w, _):  # noqa: ARG001
    de.clear_shared_over(doc, _shared(doc, w), w.kind)


def copy_look(doc, studio, w, to):  # noqa: ARG001
    lid, layers = _shared(doc, w), doc["layers"]
    if to not in layers:
        raise ValueError("That layer is no longer in the figure.")
    layers[to] = fg.copy_look(layers[lid], layers[to])


def clear_over(doc, studio, w, _):  # noqa: ARG001
    de.clear_over(doc, _panel(doc, w), w.layer)


def use_shared(doc, studio, w, _):  # noqa: ARG001
    lines.use_shared(doc, _panel(doc, w)["id"], _look(doc))


def match_bar(doc, studio, w, _):  # noqa: ARG001
    bar = bars.bar_of(doc, _panel(doc, w)["id"])
    if bar is not None:
        bars.match_colours(doc, bar, w.pid)


# ------------------------------------------------------------ 3D
def scene_add(doc, studio, w, name):
    if w.kind != "scene" or name not in SCENE:
        raise ValueError("That cannot be added here.")
    items = de.scene_block(doc, w.pid)[name]
    if len(items) >= SCENE[name][1]:
        raise ValueError(f"A 3D view has at most {SCENE[name][1]} of these.")
    if name == "isos":
        new = next_iso(studio.fields(doc), items)
    elif name == "vecs":
        new = next_vec(studio.data.run, items)
    else:
        new = dict(fg.layer_defaults("parcels", studio.fields(doc)), lw=1.5,
                   **parcel_source(studio, {x.get("name") for x in items}))
    de.write_scene(doc, w.pid, name, [*items, starting.scene_item(name, new)])


def scene_item(doc, studio, w, arg):  # noqa: ARG001
    name, _, how = str(arg).partition(":")
    items = list(de.scene_block(doc, w.pid)[name]) if w.kind == "scene" and name in SCENE else []
    to = {"up": -1, "down": 1, "remove": 0}.get(how)
    if not isinstance(w.item, int) or to is None or not 0 <= w.item < len(items):
        raise ValueError("That is no longer in the 3D view.")
    item = items.pop(w.item)
    if to:
        items.insert(min(max(w.item + to, 0), len(items)), item)
    de.write_scene(doc, w.pid, name, items)


def seed_all(doc, studio, w, _):  # noqa: ARG001
    if w.kind != "scene":
        raise ValueError("Select a 3D view.")
    de.write_scene(doc, w.pid, "stream", dict(de.scene_block(doc, w.pid)["stream"], seed_box=None))


# ------------------------------------------------------------ sections
def section_add(doc, studio, w, _):  # noqa: ARG001
    """A new section after the last; at a cross-section, one that it shows."""
    secs = doc.get("sections") or {}
    p = _panel(doc, w) if w.level == "panel" else None
    last = secs.get(p.get("section")) if p else next(reversed(secs.values()), None)
    sid = de.add_section(doc, de.twin_section(last) if last else section_defaults())
    if p:
        p["section"] = sid


def section_copy(doc, studio, w, _):  # noqa: ARG001
    de.add_section(doc, doc["sections"][_section(doc, w.item)])


def section_remove(doc, studio, w, _):  # noqa: ARG001
    why = de.remove_section(doc, _section(doc, w.item))
    if why:
        raise ValueError(why)


def section_apart(doc, studio, w, _):  # noqa: ARG001
    _section(doc, _panel(doc, w).get("section"))
    de.split_section(doc, w.pid)


# ------------------------------------------------------------ entries
def entry_add(doc, studio, w, what):
    """An entry of another source in a panel: your own data, parcels, a w budget."""
    p, here = _panel(doc, w), studio.here(doc)
    n = starting._count(here, p["kind"])
    if what == "data" and p["kind"] == "profile":
        new = [starting._as_doc(here, "profile", fg.profile_table_defaults(n))]
    elif what == "data" and p["kind"] == "line":
        new = [fg.table_defaults(n)]
    elif p["kind"] == "line" and what in ("parcels", "rates", "int"):
        pf, run = _parcels(studio), starting.own_run(here)
        if what != "parcels" and not pf.has_budget():
            raise ValueError("These parcels were not saved with a w budget.")
        src = parcel_source(studio, {x.get("name") for q in de.panels_of(doc, "line") for x in q.get("layers") or []
                                     if fg.is_parcels(x)})
        var = "w" if "w" in pf.vars else next(v for v in pf.vars if v != "mtime")
        got = [fg.parcel_series_defaults(src, var, pf.units(var), 0, n)] if what == "parcels" else \
            fg.w_budget_entries(pf, src, what, 0, 0)
        new = [dict(e, runs=[run]) for e in got]
    else:
        raise ValueError("That cannot be added here.")
    for e in new:
        e = de.plain({k: v for k, v in e.items() if k != "panel"})
        if p["kind"] == "line":
            de.add_series(p, dict(e, type="series"))
        else:
            de.add_own(p, e)


def entry_move(doc, studio, w, pid):  # noqa: ARG001
    p, to = _panel(doc, w), de.panel_by_id(doc, pid)
    if w.layer is None or to is None or to["kind"] != p["kind"]:
        raise ValueError("That panel is no longer in the figure.")
    de.move_entry(doc, w.pid, w.layer, pid)


def per_run(doc, studio, w, _):
    """A panel's copy, or an entry's, for each other run."""
    p = _panel(doc, w)
    if len(doc["runs"]) < 2:
        raise ValueError("The figure has one run: add others first (Runs).")
    if p["kind"] in ("xsec", "th"):
        rows, cols = de.grid_shape(doc)
        if rows + len(doc["runs"]) - 1 > de.MOST_LINES:
            raise ValueError(f"A grid has at most {de.MOST_LINES} rows.")
        times = {}
        for r in doc["runs"] if p.get("time_s") is not None else ():
            ts, run = de._moved(doc, p["time_s"], p["run"], r["id"]), studio.run(r["path"])
            times[r["id"]] = ts if run is None else _nearest_t([float(t) for t in run.times], ts)
        made = de.panel_per_run(doc, w.pid, times)
    elif p["kind"] in ("line", "profile") and w.layer is not None:
        made = (de.profile_per_run if p["kind"] == "profile" else de.series_per_run)(doc, p, w.layer)
    else:
        raise ValueError("That is not of one run.")
    if not made:
        raise ValueError("Every run has this already.")


# ------------------------------------------------------------ titles, size
def titles(doc, studio, w, how):
    if w.kind not in (None, "plan", "xsec", "th", "line"):
        raise ValueError("These panels are titled one by one.")
    kind = w.kind or "plan"
    if how == "clear":
        for p in de.panels_of(doc, kind):
            p["title"] = ""
            p.pop("rowlabel", None)
    elif kind == "plan":
        grid_filling.auto_titles(doc, studio.fields(doc))
    else:
        de.entry_titles(doc, kind)


def size(doc, studio, w, how):  # noqa: ARG001
    if how == "fit":
        if not de.can_follow(doc):
            raise ValueError("Only a figure of one kind of panel, in equal cells, has an automatic height.")
        doc["size_auto"] = True
        doc["size"] = list(de.kind_size(doc) or doc["size"])
    elif how not in C.SIZE_PRESETS.values() or not how:
        raise ValueError("Choose a size.")
    elif "x" in how:
        doc.update(size=[float(v) for v in how.split("x")], size_auto=False)
    else:
        doc.update(size=[float(how), float(doc["size"][1])], size_auto=de.can_follow(doc)
                   and doc["panels"][0]["kind"] in ("plan", "xsec", "table"))


DOES = {f.__name__: f for f in (
    run_add, run_remove, run_line_up, in_panel, split_shared, clear_shared, copy_look, clear_over, use_shared,
    match_bar, scene_add, scene_item, seed_all, section_add, section_copy, section_remove, section_apart,
    entry_add, entry_move, per_run, titles, size)}


# ------------------------------------------------------------ what is offered
def _b(label, what, w, arg=None, help=""):  # noqa: A002
    return dict(label=label, help=help, what=what, at=vars(w), arg=arg)


def _menu(label, what, w, options, help=""):  # noqa: A002
    return dict(label=label, help=help, what=what, at=vars(w), menu=[[str(a), b] for a, b in options])


def tab(studio, doc, where, tool):
    """The buttons at the top of a tab."""
    out, kind, level = [], where.kind, where.level
    many = len(doc["runs"]) > 1
    if level == "inset":
        return out
    if tool == "runs":
        have = {r["path"] for r in doc["runs"]}
        found = [x for x in [[r[0], r[1]] for r in studio.exporter.runs()] + [["Explore's run", studio.data.run.path]]
                 if x[1] not in have]
        if found:
            out.append(_menu("+ Run…", "run_add", where, found, "The runs beside this one, under your runs folder, and recent"))
        if many:
            now = "output" if _by_output(doc) else "time"
            out.append(_menu("Line runs up by…", "run_line_up", where, [
                [("✓ " if v == now else "") + k, v] for k, v in (("Time since each run's time zero", "time"),
                                                                 ("Output number", "output"))]))
    if tool == "layout" and level in ("figure", "kind"):
        if level == "figure":
            out.append(_menu("Size…", "size", where, [*([["Height that fits the panels", "fit"]] if de.can_follow(doc) else []),
                                                      *[[k, v] for k, v in C.SIZE_PRESETS.items() if v]]))
        if kind in ("plan", "xsec", "th", "line") or level == "figure" and de.panels_of(doc, "plan"):
            out.append(_menu("Titles…", "titles", where, [["From what each panel shows", "auto"], ["Clear them", "clear"]]))
    if tool in ("layout", "layers") and level == "panel" and kind in ("xsec", "th") and many:
        out.append(_b("One per run", "per_run", where, help="A copy of this panel for each other run, down its column"))
    if tool == "layers" and level in ("kind", "panel"):
        if kind == "scene":
            items = de.scene_block(doc, where.pid)
            out += [_b(f"+ {word}", "scene_add", where, name) for name, (word, most) in SCENE.items() if len(items[name]) < most]
            if (items.get("stream") or {}).get("seed_box"):
                out.append(_b("Seed streamlines everywhere", "seed_all", where, help="Not only in the box they were sent with"))
        if level == "kind" and kind == at_places.section_kind(doc):
            out.append(_b("+ Section", "section_add", where, help="Across the last one"))
        if level == "panel" and kind == "xsec":
            out.append(_b("New section here", "section_add", where, help="This panel shows a new section, across its own"))
            if len(de.section_panels(doc, de.panel_by_id(doc, where.pid).get("section"))) > 1:
                out.append(_b("Keep its section apart", "section_apart", where,
                              help="A copy of the section for this panel: the others keep theirs"))
        if level == "panel" and kind in ("line", "profile"):
            more = [["Your own data", "data"]]
            if kind == "line" and getattr(studio.data.run, "path", None) and P.list_sets(studio.data.run.path):
                more += [["Parcels: a variable over time", "parcels"], ["Parcels: w budget, rates", "rates"],
                         ["Parcels: w budget, integrated", "int"]]
            out.append(_menu("+ Other…", "entry_add", where, more))
    if tool in ("layers", "look") and level == "panel" and \
            any(how != "own" for _, how, _ in lines.own_changes(doc, where.pid, None, _look(doc))):
        out.append(_b("↺ All as shared", "use_shared", where,
                      help="What this panel changed of the shared layers and its kind's look goes; its own layers stay"))
    return out


def beside(studio, doc, group):
    """The buttons of one group of settings (inspector._group): a layer's, an item's, a run's."""
    w, key, names = group["where"], group["key"].rsplit("/", 1)[-1], nodes.letters(doc)
    head = key.partition(":")[0]
    if head == "run":
        gone = [names[i] for i in de.panels_of_run(doc, w.item) if i in names]
        return [] if len(doc["runs"]) < 2 or len(gone) == len(doc["panels"]) else [
            _b("Remove run", "run_remove", w, help=f"With panel {', '.join(gone)}. Undo brings them back" if gone else "")]
    if head == "sec":
        apart = de.remove_section(fg.plain_copy(doc), w.item) is None
        return [_b("Copy", "section_copy", w), *([_b("Remove", "section_remove", w)] if apart else [])]
    if head == "scene":
        name = key.split(":")[2]
        return [_b("↑", "scene_item", w, f"{name}:up", "Earlier in the list"), _b("↓", "scene_item", w, f"{name}:down", "Later in the list"),
                _b("Remove", "scene_item", w, f"{name}:remove", "Undo brings it back")]
    if head == "s":  # (a shared layer)
        lid, layers = w.layer, doc["layers"]
        out = [_menu("In panels…", "in_panel", w, [
            [("✓ " if de.draws(doc, p, lid) else "   ") + names[p["id"]], p["id"]]
            for p in nodes.in_order(doc) if p["kind"] == w.kind], "Choose a panel to draw it there, or not")]
        same = [[nodes.layer_name(lay, studio.fields(doc)), i] for i, lay in layers.items()
                if i != lid and lay["type"] == layers[lid]["type"]]
        if same:
            out.append(_menu("Copy its look to…", "copy_look", w, same,
                             "Colours, lines, style and colorbar; also range and levels when the field is the same"))
        if de.other_kinds_with(doc, w.kind, lid):
            out.append(_b("Keep apart", "split_shared", w, help="These panels get a copy: the other kinds keep this one"))
        if de.differing(doc, lid, w.kind):
            out.append(_b("↺ All as shared", "clear_shared", w, help="No panel has this layer otherwise any more"))
        return out
    if head != "p":
        return []
    p, out = de.panel_by_id(doc, w.pid), []
    ref, lay = figdraw.panel_layers(doc, p)[w.layer]
    if ref and de.overrides(de.places(doc, p)[w.layer]):
        out.append(_b("↺ As shared", "clear_over", w, help="Everything this panel changed of the layer goes back to the shared one"))
    if p["kind"] in ("plan", "xsec"):
        try:
            bar = bars.bar_of(doc, w.pid) if bars.place(doc, p) == w.layer else None
            if bar and bar["members"][0] != w.pid and bar["follows"] and bars.colours_differ(doc, bar, w.pid):
                out.append(_b("Match the colorbar", "match_bar", w, help=f"Its colours differ from panel {names[bar['members'][0]]}'s, "
                              "whose colorbar it shares"))
        except Exception:  # noqa: BLE001  (a figure that can't be drawn yet)
            pass
        return out
    others = [[f"Panel {names[q['id']]}", q["id"]] for q in de.panels_of(doc, p["kind"]) if q["id"] != w.pid]
    if others and p["kind"] != "th":
        out.append(_menu("Move to…", "entry_move", w, others))
    if len(doc["runs"]) > 1 and p["kind"] in ("line", "profile") and not fg.is_table(lay) and not fg.is_parcels(lay):
        out.append(_b("One per run", "per_run", w, help="Of several runs: one for each. Of one run: a copy for each other"))
    return out


# ------------------------------------------------------------ the panels in one go
class Fill(BaseModel):
    """The maps of a grid, written once: what its rows and columns step through."""
    action: Literal["fill"]
    rows: int = Field(ge=1, le=de.MOST_LINES)
    cols: int = Field(ge=1, le=de.MOST_LINES)
    row_dim: Literal["none", "times", "runs", "heights", "fields", "sections"]
    col_dim: Literal["none", "times", "runs", "heights", "fields", "sections"]
    run: str
    runs: list[str] = Field(default=[], max_length=100)
    time_s: FiniteFloat | None = None
    every: int = Field(1, ge=1, le=10_000)
    heights: str = Field("", max_length=1000)
    zmode: Literal["height", "level"] = "height"
    fields: list[str] = Field(default=[], max_length=100)

    def apply(self, doc, studio):
        used = [d for d in (self.row_dim, self.col_dim) if d != "none"]
        if len(used) == 2 and used[0] == used[1]:
            raise ValueError("Rows and columns can't step through the same thing.")
        runs = [_run(doc, r)["id"] for r in self.runs] or [r["id"] for r in doc["runs"]]
        first = runs[0] if "runs" in used else _run(doc, self.run)["id"]
        F, steps, time_s = studio.fields(doc), {}, self.time_s
        run = studio.run(_run(doc, first)["path"])
        times = [] if run is None else [float(t) for t in run.times]
        if time_s is not None and times:
            time_s = _nearest_t(times, time_s)
        for d in used:
            if d == "times":
                if time_s is None or not times:
                    raise ValueError("Choose the first time.")
                n = self.cols if d == self.col_dim and self.row_dim != "none" else \
                    self.rows if d == self.row_dim and self.col_dim != "none" else self.rows * self.cols
                at = times.index(time_s)
                steps[d] = [times[at + self.every * k] if at + self.every * k < len(times) else None for k in range(n)]
            elif d == "runs":
                steps[d] = runs
            elif d == "heights":
                steps[d] = _heights(self.heights)
            elif d == "fields":
                if not self.fields or any(f not in F for f in self.fields):
                    raise ValueError("Choose the fields.")
                steps[d] = [fg.layer_defaults("fill", F, f, 1.0) for f in self.fields]
            else:
                steps[d] = list(doc.get("sections") or {})
        # (what it would leave must have a panel)
        made, _ = grid_filling.fill_panels(doc, self.rows, self.cols, self.row_dim, self.col_dim, steps, run=first,
                                 time_s=None if "times" in steps else time_s, zmode=self.zmode)
        if not made:
            raise ValueError("Panels of other kinds hold every cell of that grid: make it larger.")
        style = doc.setdefault("style", {})
        cb = style.get("colorbar") or {}
        if "fields" in used and cb.get("mode", "shared") == "shared":  # (one bar can't serve several fields)
            style["colorbar"] = dict(cb, mode="row" if self.row_dim == "fields" and self.col_dim != "none" else
                                     "col" if self.col_dim == "fields" and self.row_dim != "none" else "each")
        if len(used) == 2 and not any(p.get("title") for p in de.panels_of(doc, "plan")):
            grid_filling.auto_titles(doc, F)


def filling(studio, doc):
    """What the Fill form starts from: how the maps are now, and its lists."""
    if not de.panels_of(doc, "plan"):
        return None
    was, names = grid_filling.guess_fill(doc), nodes.run_names(doc)
    runs = {r["id"]: studio.run(r["path"]) for r in doc["runs"]}
    ts, first = was["times"], (was["runs"] or [doc["runs"][0]["id"]])[0]
    of = [float(t) for t in runs[first].times] if runs[first] is not None else []
    at = [of.index(_nearest_t(of, t)) for t in ts[:2]] if of else []
    return dict(rows=was["rows"], cols=was["cols"], row_dim=was["row_dim"], col_dim=was["col_dim"], run=first,
                runs=was["runs"] if len(was["runs"]) > 1 else [], time_s=of[at[0]] if at else None,
                every=max(1, at[1] - at[0]) if len(at) > 1 else 1, heights=", ".join(f"{z:g}" for z in was["heights"]) or "1, 3, 6",
                zmode=was["zmode"], fields=was["fields"],
                dims=[[k, v] for k, v in C.GRID_DIMS.items() if v != "sections" or len(doc.get("sections") or {}) > 1],
                names=[[names[r], r] for r in runs],
                times={r: [] if run is None else [[f"{float(t) / 60:g} min", float(t)] for t in run.times] for r, run in runs.items()})


# ------------------------------------------------------------ a line's values
def values(studio, doc, w, k=None):
    """The values of the series or profile at w, a run at a time (its place in the figure), with
    your changes of them.  Nothing is computed for it but what the preview would."""
    lay = W.layer_at(doc, w)
    if lay is None or lay.get("type") not in ("series", "profile") or fg.is_table(lay) or fg.is_parcels(lay):
        raise ValueError("That has no values to change here.")
    ent, names, runs = de.to_card(doc, de.plain(lay)), nodes.run_names(doc), [dict(r) for r in doc["runs"]]
    mine = ent.get("runs", [ent["run"]] if ent.get("run") is not None else None)
    ks = [i for i in range(len(runs)) if mine is None or i in mine]
    k = k if k in ks else next(iter(ks), None)
    out = dict(runs=[[names[runs[i]["id"]], i] for i in ks], run=k, why="", rows=[], gone=0,
               at="Height (km)" if w.kind == "profile" else "Time (min)")
    if k is None:
        return dict(out, why="It is of no run.")
    if w.kind == "profile":
        tol = fg.EDIT_ZTOL
        got = studio.data.profile_get(runs[k], fg.entry_at(dict(runs=runs), ent, k), 0, 1, compute=False)
        if isinstance(got, str):
            return dict(out, why=got)
        keys, v = got
        at = keys
    else:
        tol = fg.EDIT_TOL
        spec = dict(runs=runs, series=[ent], time_label=dict((doc.get("style") or {}).get("time_label") or {}))
        got = studio.data.series_get(spec, k, 0, compute=False)
        if isinstance(got, str):
            return dict(out, why=got)
        at, v, _, _ = fg.series_of_run(spec, *got, ent, k)
        keys = got[0].times
        if v is None:
            return dict(out, why="d/dz applies to time-height panels.")
        if not np.isfinite(np.asarray(v, dtype=float)).any():
            out["why"] = "Not computed yet: the picture computes it."
    keys, at, v = (np.asarray(x, dtype=float) for x in (keys, at, v))
    rows = [dict(key=float(a), at=round(float(b), 4), computed=float(c) if math.isfinite(c) else None) for a, b, c in zip(keys, at, v)]
    for name in ("edits", "added"):
        for key, val in ((lay.get(name) or {}).get(str(k)) or {}).items():
            row = next((r for r in rows if abs(r["key"] - float(key)) < tol), None)
            if row is not None:
                row["yours"] = val
            elif name == "added":
                rows.append(dict(key=float(key), at=round(fg.axis_at(float(key), keys, at, 1.0 if w.kind == "profile" else 1 / 60), 4),
                                 computed=None, added=True, yours=val))
            else:
                out["gone"] += 1
    return dict(out, rows=sorted(rows, key=lambda r: r["key"]))


class Values(BaseModel):
    """A point of a line set by hand (value: none, left out), added (at: where on the axis), or back as
    computed; every one back (reset)."""
    action: Literal["values"]
    at: Any  # (inspector.At: checked there)
    run: int = Field(ge=0)
    how: Literal["set", "add", "back", "reset"]
    key: FiniteFloat | None = None
    value: FiniteFloat | None = None

    def apply(self, doc, studio):
        from .inspector import At
        w = At.model_validate(self.at).where(doc)
        p, lay = _panel(doc, w), W.layer_at(doc, w)
        now = values(studio, doc, w, self.run)  # (also: that it is a line of the run's)
        if now["run"] != self.run:
            raise ValueError("That run is no longer in this line.")
        held = {n: {k: dict(v) for k, v in (lay.get(n) or {}).items()} for n in ("edits", "added")}
        if self.how == "reset":
            held = {}
        elif self.key is None or self.how == "add" and self.value is None:
            raise ValueError("Give it a place and a value.")
        else:
            key, tol = self.key, fg.EDIT_ZTOL if w.kind == "profile" else fg.EDIT_TOL
            own = [r for r in now["rows"] if not r.get("added")]
            if self.how == "add" and w.kind != "profile":  # (typed on the axis, kept as model time)
                if not own:
                    raise ValueError(now["why"] or "There are no values to place it among yet.")
                key = fg.axis_at(key, [r["at"] for r in own], [r["key"] for r in own], 60.0)
            for n in held:  # (what was there goes: it may have been rounded otherwise)
                held[n][str(self.run)] = {k: v for k, v in held[n].get(str(self.run), {}).items() if abs(float(k) - key) >= tol}
            there = any(abs(r["key"] - key) < tol for r in own)
            if self.how != "back" and (there or self.value is not None):
                held["edits" if there else "added"][str(self.run)][fg.edit_key(key)] = self.value
        de.write_panel(doc, p, w.layer, {n: {k: v for k, v in held.get(n, {}).items() if v} or de.MISSING for n in ("edits", "added")})
