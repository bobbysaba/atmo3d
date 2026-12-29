"""Zoom insets: added, moved, removed, and their layers."""

import copy

from .. import draw as figdraw
from .base import panel_by_id

INSET_KINDS = figdraw.INSET_KINDS
SMALLEST_INSET = 0.04  # (of a panel: a smaller drag is a slip)
INSET_LOOK = dict(mark=True, connect=True, color="#000000", lw=1.0, ls="-", ticks=False)
INSET_PLACE = dict(loc="upper right", size=0.4, x=None, y=None, h=None)


def inset_by_id(p, iid):
    return next((ins for ins in p.get("insets") or [] if int(ins["id"]) == int(iid)), None)


def new_inset_id(doc):
    """An id no inset has (arrays go by it, in the whole figure: spec.doc)."""
    return 1 + max([int(ins["id"]) for p in doc.get("panels") or [] for ins in p.get("insets") or []]
                   or [0])


def _new_inset_ids(doc, p):
    """A panel just copied, not yet in the document: its insets get ids of their own."""
    start = new_inset_id(doc)
    for n, ins in enumerate(p.get("insets") or []):
        ins["id"] = start + n


def clear_corner(area, lims):
    """The corner of a panel whose axis limits are `lims` furthest from `area` (x0, x1, y0, y1)
    in it, where an inset of it hides the least of what it zooms in on."""
    (a, b), (c, e) = lims
    u = (0.5 * (area[0] + area[1]) - a) / ((b - a) or 1.0)
    w = (0.5 * (area[2] + area[3]) - c) / ((e - c) or 1.0)
    return f"{'lower' if w > 0.5 else 'upper'} {'left' if u > 0.5 else 'right'}"


def set_inset_area(p, ins, box, center=None):
    """What inset `ins` of panel p shows: box [x0, x1, y0, y1], in grid km for a plan view, in the
    panel's axis units for a cross-section.  center: the storm's (x, y) in grid km when the panel
    follows it, and the inset follows too, staying square, over the same part of the storm."""
    box = [round(float(v), 2) for v in box]
    if p["kind"] != "plan":
        ins["view"] = box
        return
    opts = ins.setdefault("opts", {})
    if center is None:
        opts["domain"] = dict(mode="box", box=box)
    else:
        half = round(0.5 * max(box[1] - box[0], box[3] - box[2]), 2)
        opts["domain"] = dict(mode="storm", half=half,
                              off=[round(0.5 * (box[0] + box[1]) - float(center[0]), 2),
                                   round(0.5 * (box[2] + box[3]) - float(center[1]), 2)])


def add_inset(doc, pid, box, lims=None, center=None):
    """A new zoom inset of panel pid showing box (set_inset_area), with the panel's layers, in the
    corner furthest from what it shows.  lims: the panel's axis limits, with box in those units
    (cross-section) or at the same origin (plan view).  Returns it."""
    p = panel_by_id(doc, pid)
    ins = dict(id=new_inset_id(doc), loc="upper right", size=0.4)
    if lims is not None:
        ins["loc"] = clear_corner(box, lims)
    set_inset_area(p, ins, box, center)
    p.setdefault("insets", []).append(ins)
    return ins


def remove_inset(doc, pid, iid):
    p = panel_by_id(doc, pid)
    p["insets"] = [ins for ins in p.get("insets") or [] if int(ins["id"]) != int(iid)]


def storm_centre(doc, p, now):
    """A plan view following the storm: the storm's place in grid km, which is the middle of
    what it shows, `now` [x0, x1, y0, y1] (None: it doesn't follow it)."""
    if p["kind"] != "plan" or now is None:
        return None
    res = figdraw.resolve(doc)
    q = next(x for x in res["panels"] if x["id"] == p["id"])
    if figdraw.panel_view(res, q).get("domain", {}).get("mode") != "storm":
        return None
    return 0.5 * (now[0] + now[1]), 0.5 * (now[2] + now[3])


def own_inset_layers(doc, pid, iid, own):
    """An inset's layers its own, starting as the panel's (each still following a shared layer, but
    for what it changes), or (own False) back to the panel's."""
    p = panel_by_id(doc, pid)
    ins = inset_by_id(p, iid)
    if own:
        ins["layers"] = copy.deepcopy(p.get("layers") or [])
    else:
        ins.pop("layers", None)
