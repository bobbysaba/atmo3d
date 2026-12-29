"""The figure's size: what fits its panels, and how it follows them after an edit."""

from .. import draw as figdraw
from ..draw.base import _cell
from ..kinds import KINDS
from ..spec.tables import tbl_points
from .grid import grid_shape


def sounding_size(doc):
    """A figure of soundings alone, as its automatic size has it: (width, height) in, for its
    layout, grid and how many soundings share a panel when each has a parameter table.  None:
    other kinds are there."""
    pans = doc.get("panels") or []
    if not pans or {p["kind"] for p in pans} != {"sounding"}:
        return None
    rows, cols = grid_shape(doc)
    res = figdraw.resolve(doc)
    sk = figdraw.panel_view(res, res["panels"][0]).get("skewt", {})
    lay = figdraw.sounding_layout(sk)
    w = {"side": 8.2, "hodo": 4.5}.get(lay, 5.0) * cols + 0.5
    h = (4.5 if lay == "hodo" else 5.0) * rows
    if sk.get("table"):
        h += rows * (0.45 + 0.25 * max(len(p.get("layers") or []) for p in pans))
    return float(w), float(h)


def kind_size(doc):
    """A figure of one kind with a size of its own (not plan views or cross-sections, whose height
    goes by their shape), as its automatic size has it: (width, height) in; None: otherwise."""
    pans = doc.get("panels") or []
    kinds = {p["kind"] for p in pans}
    if kinds == {"sounding"}:
        return sounding_size(doc)
    if len(kinds) != 1 or KINDS[pans[0]["kind"]].size is None:
        return None
    w, h = KINDS[pans[0]["kind"]].size(*grid_shape(doc))
    return min(16.0, float(w)), min(16.0, float(h))


def panel_shape(s, run):
    """Height / width of a panel's plotting area, of its settings s (one_panel's): the plan-view
    area at equal scale, else a usual shape for the kind of panel."""
    if s["kind"] == "plan" and s["axes"].get("equal", True):
        d = s["domain"]
        if d["mode"] == "box" and d.get("box"):
            x0, x1, y0, y1 = d["box"]
        elif d["mode"] == "full":
            x0, x1, y0, y1 = run.extent
        else:
            return 1.0
        return abs(y1 - y0) / max(abs(x1 - x0), 1e-6)
    return KINDS[s["kind"]].shape


def fit_height(s, run):
    """A figure height (in) that fits the panels at the figure's width, of its settings s: their
    shape plus room for tick labels, titles and colorbars (an estimate: the layout engine does
    the rest)."""
    w, r, c = float(s["size"][0]), int(s["rows"]), int(s["cols"])
    line = float(s["font"].get("size", 10)) / 72.0  # a line of text (in)
    outer = s["axes"].get("ticklabels", "all") != "all"
    left, right, bottom, top = 4.5 * line, 0.15, 3.6 * line, 0.15
    gx, gy = (0.15, 0.15) if outer else (4.2 * line, 3.6 * line)
    above = any(s[k].get("on") and str(s[k].get("loc", "")).startswith("above")
                for k in ("letters", "time_label"))
    if s.get("titles") or above or (s["letters"].get("on") and s["kind"] == "table"):  # (always)
        top += 1.6 * line
        gy += 1.6 * line
    if s.get("suptitle"):
        top += 2.2 * line
    if s["kind"] == "table":
        gap = 1.6 * line if top > 0.15 else 0.15  # (no tick labels: only what is above it)
        tall = tbl_points(s) / 72.0 / figdraw.TBL_FILL
        return round(max(1.0, top + 0.05 + r * tall + (r - 1) * gap), 2)
    if s.get("row_titles"):
        left += 1.6 * line
    cb = s["colorbar"]
    mode = cb.get("mode", "shared") if s["kind"] in ("plan", "xsec", "th") else "none"
    side = (cb.get("location") or ("bottom" if cb.get("orientation", "horizontal")
                                   == "horizontal" else "right")) in ("left", "right")
    if mode != "none":
        if side:
            right += 0.9
            gx += 0.9 if mode in ("each", "col") else 0.0
        else:
            bottom += 0.8
            gy += 0.8 if mode in ("each", "row") else 0.0
    pw = max(0.3, (w - left - right - (c - 1) * gx) / c)
    shape = s.get("shape") or panel_shape(s, run)  # (given: panels of several shapes)
    return round(max(1.0, bottom + top + r * pw * shape + (r - 1) * gy), 2)


def can_follow(doc):
    """Whether the figure's size can follow its panels: one kind of those moved here, on a
    plain grid (an estimate from one panel knows no spans, shares or other kinds)."""
    grid = doc.get("grid") or {}
    kinds = {p["kind"] for p in doc["panels"]}
    return len(kinds) == 1 and not kinds & {"scene"} and \
        not grid.get("widths") and not grid.get("heights") and \
        all(_cell(p)[2:] == (1, 1) for p in doc["panels"])


def follow_size(doc, run, snd_was=None):
    """A figure with an automatic size: the height of plan views or cross-sections for their
    width and grid; the size of the other kinds when what it depends on just changed
    (snd_was: what it gave before), and then a table's height, for its rows."""
    if not doc.get("size_auto") or not can_follow(doc):
        return
    kind = doc["panels"][0]["kind"]
    if kind not in ("plan", "xsec"):
        now = kind_size(doc)
        if now != snd_was and now is not None:
            doc["size"] = list(now)
        if kind != "table":
            return
    try:
        h = figure_height(doc, run)
    except (KeyError, TypeError, ValueError):  # (settings it can't estimate from)
        return
    if abs(h - float(doc["size"][1])) > 0.02:
        doc["size"] = [float(doc["size"][0]), h]


def follow_rows(doc, rows):
    """Rows came or went in a figure whose size can't follow its panels (kinds mixed, spans):
    its height by the same share, or its panels would collapse.  What to say of it, or None."""
    now = grid_shape(doc)[0]
    if now == rows or can_follow(doc):
        return None
    w, h = (float(v) for v in doc["size"])
    doc["size"] = [w, round(h * now / rows, 2)]
    return f"Height {h:g} → {doc['size'][1]:g} in, for {now} rows"


def apply(doc, fn, run, taller=True):
    """An edit, fn(doc) in place, and the figure's size after it (taller: with its rows).  What to
    say of it, or None."""
    snd, rows = kind_size(doc), grid_shape(doc)[0]
    fn(doc)
    follow_size(doc, run, snd)
    return follow_rows(doc, rows) if taller else None


def figure_height(doc, run):
    """The estimate of the height (fit_height), of the first panel's settings."""
    res = figdraw.resolve(doc)
    q = res["panels"][0]
    grid = doc.get("grid") or {}
    s = dict(figdraw.panel_view(res, q), rows=grid.get("rows", 1), cols=grid.get("cols", 1),
             size=doc["size"], suptitle=doc.get("suptitle") or "",
             titles=[p["title"] for p in doc["panels"] if p.get("title")],
             row_titles=[p["rowlabel"] for p in doc["panels"] if p.get("rowlabel")])
    if any("domain" in (p.get("opts") or {}) for p in doc["panels"]):
        s["shape"] = _mean_shape(res, grid, s, run)
    if q["kind"] == "table":  # (its tallest table's rows: entries by their panel's place)
        cols = int(grid.get("cols", 1))
        s["tables"] = [dict(lay, panel=_cell(p)[0] * cols + _cell(p)[1])
                       for p in res["panels"] for lay in p["layers"]]
    return fit_height(s, run)


def _mean_shape(res, grid, s, run):
    """Plan views with areas of their own: a row is as tall as its tallest panel, so the
    figure's height goes by the mean of those (a row with no panel: as the first panel)."""
    tall = {}
    for q in res["panels"]:
        shape = panel_shape(figdraw.panel_view(res, q), run)
        r = _cell(q)[0]
        tall[r] = max(tall.get(r, 0.0), shape)
    first = panel_shape(s, run)
    rows = int(grid.get("rows", 1))
    return sum(tall.get(r, first) for r in range(rows)) / max(rows, 1)
