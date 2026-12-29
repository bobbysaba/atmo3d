"""Changes to panels of any kind: added, copied, removed, moved, split and merged; the annotations
and the colorbar of one."""

import copy

from ..draw.base import _cell
from ..spec.doc import ann_panels, drop_annotations
from .base import panel_by_id, panels_of, places
from .grid import _cells_of, grid_shape, letters_in_order, next_panel_id
from .insets import _new_inset_ids
from .layers import new_layer_id
from .scenes import _new_panel

# ------------------------------------------------------------ splitting and merging
MOST_LINES = 12  # (rows, or columns, of a grid: as its settings allow)


def _shares(doc, across):
    grid = doc.get("grid") or {}
    return [float(v) for v in grid.get("widths" if across else "heights") or [1.0] * grid_shape(doc)[across]]


def _new_shares(doc, across, vals):
    """The columns (across) or rows are these many, with these shares."""
    grid = doc.setdefault("grid", {})
    grid["cols" if across else "rows"] = len(vals)
    key = "widths" if across else "heights"
    if max(vals) - min(vals) < 1e-6:
        grid.pop(key, None)
    else:
        grid[key] = [round(v, 6) for v in vals]


def split_panel(doc, pid, across):
    """Panel pid in two halves, side by side (across) or one over the other: itself and a copy,
    which is returned.  Where no line of the grid is at its middle one is added, and what
    it crosses spans one more: nothing else moves."""
    p, across = panel_by_id(doc, pid), int(across)
    vals, (start, n) = _shares(doc, across), (_cell(p)[across], _cell(p)[across + 2])
    half, k, before = 0.5 * sum(vals[start:start + n]), start, 0.0
    while before + vals[k] < half * 0.99:
        before += vals[k]
        k += 1
    if before + vals[k] > half * 1.01:  # (the middle is inside line k)
        if len(vals) >= MOST_LINES:
            raise ValueError(f"The grid has {MOST_LINES} {'columns' if across else 'rows'} already: merge some first.")
        vals[k:k + 1] = [half - before, before + vals[k] - half]
        for q in doc["panels"]:
            cell = list(_cell(q))
            if cell[across] > k:
                cell[across] += 1
            elif cell[across] + cell[across + 2] > k:
                cell[across + 2] += 1
            q["cell"] = cell
        _new_shares(doc, across, vals)
    new = copy_panel(doc, pid, _cell(p)[:2])
    first, second = list(_cell(p)), list(_cell(p))
    end = first[across] + first[across + 2]
    first[across + 2] = k + 1 - first[across]
    second[across], second[across + 2] = k + 1, end - k - 1
    p["cell"], new["cell"] = first, second
    letters_in_order(doc)
    return new


SIDES = {"left": (1, -1), "right": (1, 1), "above": (0, -1), "below": (0, 1)}


def merge_panel(doc, pid, side):
    """Panel pid takes the place of what is beside it on a side: empty cells, or the panels that make
    a rectangle with it, which go.  Why it can't, or None."""
    p, (across, way) = panel_by_id(doc, pid), SIDES[side]
    limit = grid_shape(doc)[across]
    lo, hi = list(_cell(p)[:2]), [_cell(p)[k] + _cell(p)[k + 2] for k in (0, 1)]
    if way < 0:
        lo[across] -= 1
    else:
        hi[across] += 1
    if lo[across] < 0 or hi[across] > limit:
        return "Nothing is on that side."
    gone, grew = [], True
    while grew:
        area = {(r, c) for r in range(lo[0], hi[0]) for c in range(lo[1], hi[1])}
        gone, grew = [q for q in doc["panels"] if q["id"] != pid and _cells_of(q) & area], False
        for q in gone:
            at = _cell(q)
            for k in (0, 1):
                a, b = min(lo[k], at[k]), max(hi[k], at[k] + at[k + 2])
                if (a, b) != (lo[k], hi[k]):
                    if k != across or (a != lo[k] if way > 0 else b != hi[k]):
                        return "The panels there do not line up with this one."
                    lo[k], hi[k], grew = a, b, True
    for q in gone:
        remove_panel(doc, q["id"])
    p["cell"] = [*lo, hi[0] - lo[0], hi[1] - lo[1]]
    _drop_lines(doc)
    letters_in_order(doc)
    return None


def _drop_lines(doc):
    """Lines of the grid that every panel spans go (what a split added, once merged again)."""
    for across in (0, 1):
        vals = _shares(doc, across)
        for k in range(len(vals) - 1, 0, -1):
            crossed = {x for p in doc["panels"] if _cell(p)[across] < k < _cell(p)[across] + _cell(p)[across + 2]
                       for x in range(_cell(p)[1 - across], _cell(p)[1 - across] + _cell(p)[3 - across])}
            if len(crossed) < grid_shape(doc)[1 - across]:
                continue
            vals[k - 1:k + 1] = [vals[k - 1] + vals[k]]
            for p in doc["panels"]:
                cell = list(_cell(p))
                if cell[across] >= k:
                    cell[across] -= 1
                elif cell[across] + cell[across + 2] > k:
                    cell[across + 2] -= 1
                p["cell"] = cell
            _new_shares(doc, across, vals)


# ------------------------------------------------------------ panels of any kind
AXES_LOOK = ("ticks", "ticklabels", "minor", "tickdir", "frame_lw", "title_bold", "title_loc")


def seed_kind(doc, kind, start, labels=("", "")):
    """A kind new to the figure: its settings from `start` (a new figure's, {key: settings}),
    its axes looking like those of the kinds already there, with its own axis labels."""
    kinds = doc.setdefault("kinds", {})
    if kind in kinds:
        return
    have = next((k["axes"] for k in kinds.values() if isinstance(k.get("axes"), dict)), None)
    new = copy.deepcopy(start)
    axes = dict(new.get("axes") or {})
    if have is not None:
        axes.update({k: have[k] for k in AXES_LOOK if k in have})
    axes.update(xlabel=labels[0], ylabel=labels[1])
    new["axes"] = axes
    kinds[kind] = new


def label_places(doc, p, kind_info, all_kinds):
    """A new panel's letter and time label go where its kind has them, unless the figure's were
    moved by hand (they are at no kind's place): as its own settings, since style holds one
    place for the whole figure."""
    style = doc.get("style") or {}
    places_of = dict(letters=("letter_at", "lower left"), time_label=("time_at", "lower right"))
    for block, (attr, fallback) in places_of.items():
        now = (style.get(block) or {}).get("loc", fallback)
        want = getattr(kind_info, attr)
        if now != want and now in {getattr(k, attr) for k in all_kinds}:
            opts = p.setdefault("opts", {})
            opts[block] = dict(opts.get(block) or {}, loc=want)


def add_panel(doc, kind, cell, layers=None, **keys):
    """A new panel at (row, col) in one cell, with its layers and other keys.  Returns it."""
    pid = next_panel_id(doc)
    p = dict(id=pid, kind=kind, cell=[int(cell[0]), int(cell[1]), 1, 1], run=None, time_s=None,
             title="", layers=list(layers or []), insets=[])
    p.update(keys)
    doc.setdefault("panels", []).append(p)
    letters_in_order(doc)
    return p


def plan_panel(doc, cell, run, time_s, start_layers=(), section=None):
    """A new plan view at cell: as the last plan view is, but for its titles; the first draws
    the shared layers there are (none: start_layers, shared from now on)."""
    mine = panels_of(doc, "plan")
    new_id = next_panel_id(doc)
    if mine:
        p = _new_panel(doc, new_id, mine[-1], "plan")
        doc["panels"].append(p)
    else:
        if not doc.get("layers"):
            for lay in start_layers:
                doc.setdefault("layers", {})[new_layer_id(doc)] = copy.deepcopy(lay)
        p = _new_panel(doc, new_id, None, "plan")
        p.update(run=run, time_s=time_s)
        doc["panels"].append(p)
    p["cell"] = [int(cell[0]), int(cell[1]), 1, 1]
    if p.get("section") is None:
        secs = doc.setdefault("sections", {})
        if not secs and section is not None:
            secs["s0"] = copy.deepcopy(section)
        if secs:
            p["section"] = next(iter(secs))
    letters_in_order(doc)
    return p


def copy_panel(doc, pid, cell):
    """A copy of panel pid at (row, col), in one cell, without its row label.  Returns it."""
    new = copy.deepcopy(panel_by_id(doc, pid))
    new.pop("rowlabel", None)
    new.update(id=next_panel_id(doc), cell=[int(cell[0]), int(cell[1]), 1, 1])
    _new_inset_ids(doc, new)
    doc["panels"].append(new)
    copy_annotations(doc, pid, new["id"])
    letters_in_order(doc)
    return new


def remove_panel(doc, pid):
    """Panel pid out of the figure; its cell stays empty.  Shared layers stay in the document
    (a plan view added later finds them)."""
    doc["panels"] = [p for p in doc["panels"] if p["id"] != pid]
    drop_annotations(doc, {pid})
    letters_in_order(doc)


def move_entry(doc, pid, j, other):
    """Layer j of panel pid (one of its own) to the end of panel `other`'s."""
    item = places(doc, panel_by_id(doc, pid))[j]
    panel_by_id(doc, pid)["layers"].remove(item)
    panel_by_id(doc, other).setdefault("layers", []).append(item)


# ------------------------------------------------------------ annotations
def set_panel_colorbar(doc, pid, show=None, group=None):
    """Panel pid's part in the colorbars: whether its colours have a bar (show), and the bar it
    shares with the panels naming the same one (group; blank: as the figure's mode says)."""
    p = panel_by_id(doc, pid)
    cb = dict(p.get("colorbar") or {})
    if show is not None:
        cb.pop("show", None)
        if not show:
            cb["show"] = False
    if group is not None:
        cb.pop("group", None)
        if group.strip():
            cb["group"] = group.strip()
    if cb:
        p["colorbar"] = cb
    else:
        p.pop("colorbar", None)


def copy_annotations(doc, pid, new):
    """Panel `new` is a copy of pid: what is in pid is in the copy too."""
    for a in doc.get("annotations") or []:
        ids = ann_panels(a)
        if pid in ids and -1 not in ids:
            a["panel"] = [*ids, new]


def new_annotation(kind, panel, lims=None):
    """A new annotation of a kind: in the middle of the panel, so it
    shows.  lims: the (xlim, ylim) of the axis units; None: as fractions of the panel."""
    if lims is None:
        coords, (x, y), dx, dy = "axes", (0.5, 0.5), 0.15, 0.15
    else:
        (x0, x1), (y0, y1) = lims
        coords, x, y = "data", 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        dx, dy = 0.15 * (x1 - x0), 0.15 * (y1 - y0)
    r = min(abs(dx), abs(dy)) if coords == "data" else 0.15
    if kind in ("curve", "front", "polygon"):
        pts = [[x - dx, y - dy], [x, y + dy / 2], [x + dx, y - dy]]
        return dict(kind=kind, panel=panel, coords=coords, pts=[[round(v, 2) for v in p] for p in pts],
                    lw=1.5, **(dict(front="cold", color="", size=9.0) if kind == "front" else dict(color="#000000")))
    return dict(kind=kind, panel=panel, coords=coords, x=round(x, 2), y=round(y, 2),
                x2=round(x + dx, 2), y2=round(y + dy, 2), r=round(r, 2),
                text={"text": "A", "legend": "Entry"}.get(kind, ""), color="#000000",
                size=10.0 if kind != "marker" else 8.0, lw=1.5,
                ls="--" if kind in ("vline", "hline") else "-")
