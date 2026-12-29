"""Filling the grid with panels that step through times, runs, fields, heights or sections, their
titles, and a look setting copied from one panel to others."""

from .. import draw as figdraw
from ..draw.base import _cell
from ..spec.doc import drop_annotations
from .base import panel_by_id, panels_of
from .grid import next_panel_id, settle_grid
from .layers import set_height, write_panel
from .runs import _moved, run_index
from .scenes import _new_panel


def _taken(doc, kind):
    """The cells panels of other kinds hold."""
    out = set()
    for p in doc.get("panels") or []:
        if p["kind"] != kind:
            r, c, rs, cs = _cell(p)
            out.update((r + a, c + b) for a in range(rs) for b in range(cs))
    return out


def _targets(rows, cols, row_dim, col_dim, steps, taken):
    """[(row, column), {dim: its value}] of each panel to fill: two dimensions step through
    the rows and columns, one fills the free cells row by row; a cell past what it lists, or
    with None: none.  A list of fields or heights with nothing in it: as if not asked for."""
    both = "none" not in (row_dim, col_dim)
    dims = [d for d in (row_dim, col_dim) if d != "none"]
    out, free = [], 0
    for r in range(rows):
        for c in range(cols):
            if (r, c) in taken:
                continue
            pairs = ((row_dim, r), (col_dim, c)) if both else [(d, free) for d in dims]
            free += 1
            cell, ok = {}, True
            for d, j in pairs:
                items = steps.get(d) or []
                if not items and d in ("fields", "heights"):
                    continue
                if j >= len(items) or items[j] is None:
                    ok = False
                    break
                cell[d] = items[j]
            if ok:
                out.append(((r, c), cell))
    return out


def _first_fill(doc, p):
    """Place of panel p's first fill layer, or None."""
    return next((j for j, (_, lay) in enumerate(figdraw.panel_layers(doc, p))
                 if lay.get("type") == "fill"), None)


def _is_step(doc, p, cell):
    """Whether panel p already is what cell asks for."""
    for d, v in cell.items():
        if d == "times" and abs(float(p.get("time_s") or -1e9) - float(v)) > 1.0:
            return False
        if d == "runs" and p.get("run") != v:
            return False
        if d == "heights" and (p.get("z") is None or abs(float(p["z"]) - float(v)) > 1e-6):
            return False
        if d == "sections" and p.get("section") != v:
            return False
        if d == "fields":
            j = _first_fill(doc, p)
            if j is None or figdraw.panel_layers(doc, p)[j][1].get("field") != v.get("field"):
                return False
    return bool(cell)


def fill_panels(doc, rows, cols, row_dim="none", col_dim="none", steps=None, run=None,
                time_s=None, zmode="height", kind="plan"):
    """Write the panels of a grid, once: no rule is kept, run it again to change them.

    row_dim, col_dim: what the rows and columns step through ("times", "heights", "runs",
    "fields", "sections", or "none"; one alone fills the grid row by row).  steps: {dim: its
    list}: times as model times in the first listed run's (or `run`'s) outputs, moved for the
    others by time zero; heights in km (zmode: or model levels); runs as ids; fields as the
    fill's settings; sections as ids.  run, time_s: every panel's, where neither steps.

    A panel that is already what a cell asks for goes there, keeping what was set on it; two
    dimensions then keep a panel in its cell, the rest take the panels left in reading order.
    Times and runs are written over; layers stay.  New panels draw the first panel's shared
    layers.  Panels left over go.  Returns (how many panels, how many gone)."""
    steps = steps or {}
    pool = panels_of(doc, kind)
    like = pool[0] if pool else None
    targets = _targets(rows, cols, row_dim, col_dim, steps, _taken(doc, kind))
    place = [None] * len(targets)
    for n, (_, cell) in enumerate(targets):
        hit = next((p for p in pool if _is_step(doc, p, cell)), None)
        if hit is not None:
            place[n] = hit
            pool.remove(hit)
    if "none" not in (row_dim, col_dim):
        for n, (at, _) in enumerate(targets):
            hit = next((p for p in pool if tuple(_cell(p)[:2]) == at), None)
            if place[n] is None and hit is not None:
                place[n] = hit
                pool.remove(hit)
    next_id = next_panel_id(doc)
    runs = steps.get("runs") or []
    time_run = runs[0] if runs else run
    for n, (at, cell) in enumerate(targets):
        p = place[n]
        if p is None and pool:
            p = pool.pop(0)
        if p is None:
            p = _new_panel(doc, next_id, like, kind)
            next_id += 1
            doc["panels"].append(p)
        p["cell"] = [at[0], at[1], 1, 1]
        p.pop("letter", None)
        rid = cell.get("runs", run if run is not None else p.get("run"))
        p["run"] = rid
        ts = cell.get("times", time_s)
        if ts is not None:
            p["time_s"] = _moved(doc, ts, time_run, rid) if time_run is not None else float(ts)
        if "sections" in cell:
            p["section"] = cell["sections"]
        if "heights" in cell:
            set_height(doc, p, cell["heights"], zmode)
        elif p.get("z") is not None:
            set_height(doc, p, None)
        if "fields" in cell:
            j = _first_fill(doc, p)
            if j is not None:
                write_panel(doc, p, j, {k: v for k, v in cell["fields"].items()
                                        if k not in ("z", "mode", "on", "type")})
    gone = {p["id"] for p in pool}
    drop_annotations(doc, gone)
    doc["panels"] = sorted((p for p in doc["panels"] if p["id"] not in gone),
                           key=lambda p: _cell(p)[:2])
    grid = doc.setdefault("grid", {})
    if (int(grid.get("rows", 1)), int(grid.get("cols", 1))) != (rows, cols):
        grid.pop("widths", None)
        grid.pop("heights", None)
    grid.update(rows=int(rows), cols=int(cols))
    letters = (doc.get("style") or {}).get("letters")
    if isinstance(letters, dict) and letters.get("auto"):  # (one panel: no letter)
        letters["on"] = len(doc["panels"]) > 1
    settle_grid(doc)  # (panels of other kinds past the new edge)
    return len(targets), len(gone)


def guess_fill(doc, kind="plan"):
    """What the tool starts from: how the panels of a kind are now.  {rows, cols, row_dim,
    col_dim, run, runs, times (their model times), heights, fields}."""
    grid = doc.get("grid") or {}
    rows, cols = int(grid.get("rows", 1)), int(grid.get("cols", 1))
    mine = panels_of(doc, kind)
    times = list(dict.fromkeys(float(p["time_s"]) for p in mine if p.get("time_s") is not None))
    runs = list(dict.fromkeys(p["run"] for p in mine if p.get("run") is not None))
    heights = list(dict.fromkeys(float(p["z"]) for p in mine if p.get("z") is not None))
    fields = []
    for p in mine:
        j = _first_fill(doc, p)
        if j is not None:
            fields.append(figdraw.panel_layers(doc, p)[j][1].get("field"))
    fields = list(dict.fromkeys(f for f in fields if f))
    across = [d for d, n in (("runs", len(runs)), ("fields", len(fields)),
                             ("heights", len(heights)), ("times", len(times))) if n > 1]
    row_dim, col_dim = "none", across[-1] if across else "none"
    if len(across) >= 2:
        row_dim = across[0]
    return dict(rows=rows, cols=cols, row_dim=row_dim, col_dim=col_dim, runs=runs, times=times,
                heights=heights, fields=fields, zmode=mine[0].get("zmode", "height")
                if mine else "height")


def auto_titles(doc, fields=None, kind="plan"):
    """Titles from what differs between a kind's panels: run, field and height (panels
    differing only in time: the field, as the time is labelled).  Rows and columns both
    stepping: column titles on the top row, row labels at the left.  Titles that name the runs
    turn the run labels off."""
    mine = panels_of(doc, kind)

    def run_of(p):
        return p.get("run")

    def field_of(p):
        j = _first_fill(doc, p)
        return None if j is None else figdraw.panel_layers(doc, p)[j][1].get("field")

    def field_word(f):
        if f is None:
            return ""
        return fields[f].label if fields is not None and f in fields else str(f)

    def z_word(p):
        if p.get("z") is None:
            return ""
        return f"k = {int(round(float(p['z'])))}" if p.get("zmode") == "level" \
            else f"{float(p['z']):g} km"

    names = {r["id"]: r.get("label") or str(r.get("path", "")).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
             for r in doc.get("runs") or []}
    many = {k: len({f(p) for p in mine}) > 1 for k, f in (
        ("run", run_of), ("field", field_of), ("z", z_word))}

    def words(p):
        out = []
        if many["run"]:
            out.append(names.get(p.get("run"), ""))
        if many["field"]:
            out.append(field_word(field_of(p)))
        if many["z"]:
            out.append(z_word(p))
        return " – ".join(x for x in out if x)

    def since(p):  # (the time since its run's time zero: alike in panels lined up)
        if p.get("time_s") is None:
            return None
        return round(float(p["time_s"]) / 60.0 - figdraw.run_t0(view, run_index(doc, p["run"])), 3)

    def time_word(p):
        k = run_index(doc, p["run"])
        return figdraw.time_text(float(p["time_s"]), figdraw.run_time_opts(view, k, p["time_s"]))

    view = dict(runs=doc.get("runs") or [], time_label=(doc.get("style") or {}).get("time_label"))
    sides = [(run_of, lambda p: names.get(p.get("run"), "")),
             (field_of, lambda p: field_word(field_of(p))),
             (z_word, z_word), (since, time_word)]

    def along(p, axis):
        return _along(p, mine, axis, sides)

    rows = sorted({_cell(p)[0] for p in mine})
    cols = sorted({_cell(p)[1] for p in mine})
    if len(mine) == len(rows) * len(cols) > 1 and len(rows) > 1 and len(cols) > 1 and \
            all(along(p, 0) and along(p, 1) for p in mine):
        for p in mine:
            r, c = _cell(p)[:2]
            p["title"] = along(p, 1) if r == rows[0] else ""
            if c == cols[0]:
                p["rowlabel"] = along(p, 0)
            else:
                p.pop("rowlabel", None)
    else:
        one_field = field_word(field_of(mine[0])) if mine else ""
        for p in mine:
            p["title"] = words(p) or one_field
            p.pop("rowlabel", None)
    if many["run"]:
        style = doc.setdefault("style", {})
        style["run_label"] = dict(style.get("run_label") or {}, on=False)


def _along(p, mine, axis, words):
    """The words of what stays the same along a row (axis 0) or a column (axis 1) of p and
    differs across the other side.  words: [(what a panel has of it, that in words)]."""
    r = _cell(p)[axis]
    same = [q for q in mine if _cell(q)[axis] == r]
    other = [q for q in mine if _cell(q)[axis] != r]
    out = []
    for f, word in words:
        here = {f(q) for q in same}
        if len(here) == 1 and {f(q) for q in other} != here and f(p) not in (None, ""):
            out.append(word(p))
    return " – ".join(x for x in out if x)


def position_key(doc, part, location):
    """Snap a legend to a corner or the common colorbar setting to an edge."""
    if part.part == "colorbar":
        from ..schema.look import CB_PLACE
        doc.setdefault("style", {}).setdefault("colorbar", {}).update(CB_PLACE.read(location))
    elif part.part == "own legend":
        from ..draw.v2 import LEGEND_OPTS
        p = panel_by_id(doc, part.panel)
        block, names = LEGEND_OPTS[p["kind"]]
        opts = p.setdefault("opts", {}).setdefault(block, {})
        for name in names:
            opts.update({name + "_loc": location, name + "_anchor": None})
    else:
        doc.setdefault("style", {}).setdefault("legend", {}).update(loc=location, anchor=None)
