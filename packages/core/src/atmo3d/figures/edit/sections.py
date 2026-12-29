"""Changes to cross-sections and the panels that show them, and what clicks place on a plan view."""

import copy
import json

from .. import draw as figdraw
from ..draw.base import _cell
from ..spec.sections import section_defaults
from .base import MISSING, panel_by_id, panels_of
from .grid import free_cells, grid_shape, letters_in_order, next_panel_id, set_grid
from .insets import _new_inset_ids
from .layers import new_layer_id
from .scenes import _new_panel


# ------------------------------------------------------------ sections
def new_section_id(doc):
    have = doc.get("sections") or {}
    n = len(have)
    while f"s{n}" in have:
        n += 1
    return f"s{n}"


def add_section(doc, geom):
    """A new section's geometry (a copy; without a card's run, time and panel).  Returns its
    id."""
    sid = new_section_id(doc)
    doc.setdefault("sections", {})[sid] = copy.deepcopy(
        {k: v for k, v in geom.items() if k not in ("run", "time_s", "panel")})
    return sid


def twin_section(geom):
    """A new section after geom: an x–z one's y–z twin, along the motion's across one, and
    back; no label of its own."""
    swap = {"x": "y", "y": "x", "along": "across", "across": "along"}
    return dict(geom, label="", orient=swap.get(geom.get("orient"), geom.get("orient")))


def write_section(doc, sid, changes):
    """Keys changed on a section (MISSING: no longer there)."""
    sec = doc["sections"][sid]
    for k, v in changes.items():
        if v is MISSING:
            sec.pop(k, None)
        else:
            sec[k] = v


def section_panels(doc, sid, kind="xsec"):
    """The panels of a kind showing section sid, in reading order."""
    return [p for p in panels_of(doc, kind) if p.get("section") == sid]


def split_section(doc, pid):
    """Panel pid gets a copy of its section of its own, so changes to it stay there.  Returns
    the copy's id."""
    p = panel_by_id(doc, pid)
    p["section"] = add_section(doc, doc["sections"][p["section"]])
    return p["section"]


def remove_section(doc, sid):
    """A section no cross-section shows out of the figure; plan views naming it go to the first
    left.  Why it can't be (a panel shows it, or it is the last), or None."""
    from . import nodes
    using = section_panels(doc, sid)
    if using:
        names = nodes.letters(doc)
        return f"Panel{'s' if len(using) > 1 else ''} " + ", ".join(
            names[p["id"]] for p in using) + " show" + ("" if len(using) > 1 else "s") + " it."
    if len(doc.get("sections") or {}) < 2:
        return "A figure keeps one section."
    del doc["sections"][sid]
    first = next(iter(doc["sections"]))
    for p in doc.get("panels") or []:
        if p.get("section") == sid:
            p["section"] = first
    return None


def xsec_panel(doc, cell, run, time_s, start_layers=(), section=None):
    """A new cross-section at cell.  After another: like it (run, time, layers), showing a new
    section, its twin.  The first: at the run and time of the last plan view, drawing its shared
    layers but section lines and sectors, which a section doesn't draw (no plan view: run, time_s
    and every shared layer; none: start_layers, shared from now on), showing the first section
    of the figure (none: `section`)."""
    mine = panels_of(doc, "xsec")
    new_id = next_panel_id(doc)
    if mine:
        p = _new_panel(doc, new_id, mine[-1], "xsec")
        p["section"] = add_section(doc, twin_section(doc["sections"][mine[-1]["section"]]))
    else:
        plans = panels_of(doc, "plan")
        like = plans[-1] if plans else None
        if not doc.get("layers") and like is None:
            for lay in start_layers:
                doc.setdefault("layers", {})[new_layer_id(doc)] = copy.deepcopy(lay)
        refs = [x["ref"] for x in like.get("layers") or [] if figdraw.is_ref(x)] if like \
            else list(doc.get("layers") or {})
        p = dict(id=new_id, kind="xsec", run=like["run"] if like else run,
                 time_s=like["time_s"] if like else time_s, title="", insets=[],
                 layers=[dict(ref=i, over={}) for i in refs if i in (doc.get("layers") or {})
                         and doc["layers"][i].get("type")
                         not in ("line", "sector", "boundaries")])
        secs = doc.setdefault("sections", {})
        if not secs and section is not None:
            add_section(doc, section)
        p["section"] = next(iter(secs))
    p["cell"] = [int(cell[0]), int(cell[1]), 1, 1]
    doc["panels"].append(p)
    letters_in_order(doc)
    return p


def _cell_below(doc, r, c):
    """The first free cell under (r, c) in its column, the grid growing a row if none is."""
    free = free_cells(doc)
    hit = next((x for x in free if x[1] == c and x[0] > r), None)
    if hit is not None:
        return hit
    rows, cols = grid_shape(doc)
    set_grid(doc, rows + 1, cols)
    return rows, c


def panel_per_run(doc, pid, times=None):
    """A copy of panel pid (a cross-section or a time-height panel) for each other run, down its
    column, each with its layers and section.  A run with the same section or series already
    there is skipped.  times: {run id: the copy's time}.  Returns how many were made."""
    p = panel_by_id(doc, pid)
    kind = p["kind"]

    def what(q):
        return q.get("section") if kind == "xsec" else json.dumps(
            ((q.get("layers") or [{}])[0]).get("recipe"), sort_keys=True, default=float)

    have = {(q.get("run"), what(q)) for q in panels_of(doc, kind)}
    made = 0
    for r in doc["runs"]:
        rid = r["id"]
        if (rid, what(p)) in have:
            continue
        new = copy.deepcopy(p)
        new.pop("rowlabel", None)
        new.pop("letter", None)
        at = _cell_below(doc, *_cell(p)[:2])
        new.update(id=next_panel_id(doc), run=rid,
                   cell=[int(at[0]), int(at[1]), 1, 1])
        if kind == "th":
            for item in new.get("layers") or []:
                item["runs"] = [rid]
        if times and rid in times:
            new["time_s"] = float(times[rid])
        _new_inset_ids(doc, new)
        doc["panels"].append(new)
        made += 1
    letters_in_order(doc)
    return made


# ------------------------------------------------------------ placing by clicks
def place_section(doc, pid, a, b):
    """A-B (grid km) from two clicks in plan view pid: into the panel's section if that is an A-B
    one, else the first A-B section, else the only section, else a new one, which the panel then
    shows.  Returns its id."""
    p = panel_by_id(doc, pid)
    secs = doc.setdefault("sections", {})
    sid = p.get("section") if secs.get(p.get("section"), {}).get("orient") == "ab" else None
    sid = sid or next((i for i, s in secs.items() if s.get("orient") == "ab"), None)
    if sid is None and len(secs) == 1:
        sid = next(iter(secs))
    if sid is None:
        sid = add_section(doc, section_defaults(orient="ab", pos="fixed"))
    write_section(doc, sid, dict(orient="ab", a=[float(v) for v in a], b=[float(v) for v in b]))
    p["section"] = sid
    return sid


def set_area(doc, box, kind="plan", pid=None):
    """The kind's panels, or panel pid alone, show the fixed box [x0, x1, y0, y1] (grid km)."""
    if pid is None:
        k = doc.setdefault("kinds", {}).setdefault(kind, {})
    else:
        k = panel_by_id(doc, pid).setdefault("opts", {})
    k["domain"] = dict(k.get("domain") or {}, mode="box", box=[round(float(v), 2) for v in box])
