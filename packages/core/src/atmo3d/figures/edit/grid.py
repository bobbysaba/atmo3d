"""The grid: its shape and shares, where panels sit, and the panels it has no room for."""

from .. import draw as figdraw
from ..draw.base import _cell
from ..spec.doc import drop_annotations
from .base import OFF_GRID, panel_by_id


def grid_shape(doc):
    grid = doc.get("grid") or {}
    return int(grid.get("rows", 1)), int(grid.get("cols", 1))


def _cells_of(p):
    r, c, rs, cs = _cell(p)
    return {(r + a, c + b) for a in range(rs) for b in range(cs)}


def free_cells(doc):
    """The cells of the grid no panel covers, in reading order."""
    rows, cols = grid_shape(doc)
    taken = {x for p in doc.get("panels") or [] for x in _cells_of(p)}
    return [(r, c) for r in range(rows) for c in range(cols) if (r, c) not in taken]


def _fit_ratios(vals, n):
    """A list of column or row shares for n of them: cut, or the new ones as wide as the
    average."""
    vals = [float(v) for v in vals]
    return vals[:n] + [sum(vals) / len(vals)] * (n - len(vals))


def next_panel_id(doc):
    """An id no panel has, on the grid or set aside."""
    return 1 + max([p["id"] for p in [*(doc.get("panels") or []), *(doc.get(OFF_GRID) or [])]]
                   or [-1])


def _shape(doc, rows, cols):
    """The grid's rows and columns; its shares follow (set_shares)."""
    grid = doc.setdefault("grid", {})
    grid.update(rows=int(rows), cols=int(cols))
    for key, n in (("widths", int(cols)), ("heights", int(rows))):
        if grid.get(key):
            grid[key] = _fit_ratios(grid[key], n)


def _back_in(doc, p, cell):
    """Panel p, set aside, into the figure at cell.  What went while it was aside is gone from
    it: shared layers, its run."""
    doc[OFF_GRID] = [q for q in doc[OFF_GRID] if q["id"] != p["id"]]
    if not doc[OFF_GRID]:
        del doc[OFF_GRID]
    p["cell"] = list(cell)
    p["layers"] = [x for x in p.get("layers") or [] if not figdraw.is_ref(x)
                   or x["ref"] in (doc.get("layers") or {})]
    if p.get("run") is not None and all(r["id"] != p["run"] for r in doc.get("runs") or []):
        p["run"] = doc["runs"][0]["id"]
    doc["panels"].append(p)


def _take_back_aside(doc):
    """Those set aside into the grid: to their own cells if free, then any free ones.  How many."""
    rows, cols = grid_shape(doc)
    n = 0
    for p in list(doc.get(OFF_GRID) or []):
        r, c, rs, cs = _cell(p)
        taken = {x for q in doc["panels"] for x in _cells_of(q)}
        if r + rs <= rows and c + cs <= cols and not _cells_of(p) & taken:
            _back_in(doc, p, [r, c, rs, cs])
            n += 1
    for p in list(doc.get(OFF_GRID) or []):
        free = free_cells(doc)
        if free:
            _back_in(doc, p, [*free[0], 1, 1])
            n += 1
    return n


def settle_grid(doc):
    """The panels and the grid as it now is.  A panel running over the edge is cut to it; one
    starting past it takes a free cell; with none free it is set aside: kept in the document
    under OFF_GRID, not drawn, until there is room.  Those aside return when a cell is free.
    Returns what became of them, as a line, or None."""
    from . import nodes
    rows, cols = grid_shape(doc)
    names = nodes.letters(doc)
    off = []
    for p in nodes.in_order(doc):
        r, c, rs, cs = _cell(p)
        if r >= rows or c >= cols:
            off.append(p)
            continue
        if r + rs > rows or c + cs > cols:
            p["cell"] = [r, c, min(rs, rows - r), min(cs, cols - c)]
    if off:
        gone = {p["id"] for p in off}
        doc["panels"] = [p for p in doc["panels"] if p["id"] not in gone]
    moved, aside = [], []
    for p in off:
        free = free_cells(doc)
        if free:
            p["cell"] = [*free[0], 1, 1]
            doc["panels"].append(p)
            moved.append(p)
        else:
            doc.setdefault(OFF_GRID, []).append(p)
            aside.append(p)
    back = 0 if aside else _take_back_aside(doc)
    if off or back:
        letters_in_order(doc)
    said = []
    if moved:
        said.append("Moved to a free cell: panel " + ", ".join(names[p["id"]] for p in moved) + ".")
    if aside:
        said.append(f"No room for panel{'s' if len(aside) > 1 else ''} "
                    + ", ".join(names[p["id"]] for p in aside) + ": set aside, not drawn, and "
                    "back when the grid has room.")
    if back:
        said.append(f"Back on the grid: {back} panel{'s' if back > 1 else ''} set aside.")
    return " ".join(said) or None


def set_grid(doc, rows, cols):
    """The grid's rows and columns.  Any size can be asked for: panels that no longer fit are
    moved or set aside (settle_grid).  Returns what became of them, as a line, or None."""
    _shape(doc, rows, cols)
    return settle_grid(doc)


def bring_back(doc):
    """Every panel set aside onto the grid, which grows if it has to."""
    while doc.get(OFF_GRID):
        p = doc[OFF_GRID][0]
        at = next_cell(doc)
        _back_in(doc, p, [at[0], at[1], 1, 1])
    letters_in_order(doc)


def forget_aside(doc):
    """The panels set aside gone for good."""
    gone = {p["id"] for p in doc.pop(OFF_GRID, [])}
    drop_annotations(doc, gone)


def set_shares(doc, key, vals):
    """The columns' ("widths") or rows' ("heights") shares of the figure; none: equal.  Why it
    can't be, or None."""
    n = grid_shape(doc)[key == "widths"]
    word = "column" if key == "widths" else "row"
    grid = doc.setdefault("grid", {})
    if not vals:
        grid.pop(key, None)
        return None
    if len(vals) != n or min(vals) <= 0:
        return f"That needs {n} numbers above 0, one for each {word}."
    grid[key] = [float(v) for v in vals]
    return None


def next_cell(doc, grow=None):
    """Where a new panel goes: the first free cell (grow "row" or "col": in a new row or
    column, as also when none is free).  Grows the grid when it has to."""
    rows, cols = grid_shape(doc)
    free = free_cells(doc)
    if free and grow is None:
        return free[0]
    if grow is None:
        grow = "col" if rows == 1 else "row"
    if grow == "col":
        _shape(doc, rows, cols + 1)
        return 0, cols
    _shape(doc, rows + 1, cols)
    return rows, 0


def place_problem(doc, pid, cell):
    """Why panel pid can't take cell [row, col, rowspan, colspan], or None (a panel of the
    same shape exactly there is no problem: they swap)."""
    from . import nodes
    rows, cols = grid_shape(doc)
    r, c, rs, cs = cell
    if min(rs, cs) < 1 or r < 0 or c < 0 or r + rs > rows or c + cs > cols:
        return f"That is off the grid of {rows} × {cols}: make the grid larger first."
    p = panel_by_id(doc, pid)
    wanted = {(r + a, c + b) for a in range(rs) for b in range(cs)}
    names = nodes.letters(doc)
    hit = [q for q in nodes.in_order(doc) if q["id"] != pid and wanted & _cells_of(q)]
    if len(hit) == 1 and list(_cell(hit[0])) == list(cell) and _cell(p)[2:] == _cell(hit[0])[2:]:
        return None
    if hit:
        return f"Panel{'s' if len(hit) > 1 else ''} {', '.join(names[q['id']] for q in hit)} " \
               f"{'are' if len(hit) > 1 else 'is'} there."
    return None


def place_panel(doc, pid, cell):
    """Panel pid at cell (a panel of its shape exactly there takes its place).  Why it can't
    be, or None."""
    why = place_problem(doc, pid, cell)
    if why:
        return why
    p = panel_by_id(doc, pid)
    for q in doc["panels"]:
        if q["id"] != pid and list(_cell(q)) == [int(v) for v in cell]:
            q["cell"] = list(_cell(p))
    p["cell"] = [int(v) for v in cell]
    letters_in_order(doc)
    return None


def letters_in_order(doc):
    """Panels were added, moved or removed: letters go by reading order (a conversion's held
    letters, kept to match the old drawing, no longer mean anything), and a figure whose
    letters follow the count has them with more than one panel."""
    for p in doc.get("panels") or []:
        p.pop("letter", None)
    letters = (doc.get("style") or {}).get("letters")
    if isinstance(letters, dict) and letters.get("auto"):
        letters["on"] = len(doc.get("panels") or []) > 1
