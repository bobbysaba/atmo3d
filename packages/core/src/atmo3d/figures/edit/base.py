"""What the changes to a figure document share: finding a panel, its layer items, and what each changes."""

import json

from .. import draw as figdraw
from ..draw.base import _cell

MISSING = object()  # (a key a layer no longer has)
OFF_GRID = "off_grid"  # (the document's panels with no room on the grid: not drawn; settle_grid)
HEIGHT_KEYS = ("z", "mode")  # (what a panel's own height writes in its layers)


def plain(x):
    """x as JSON would give it back."""
    return json.loads(json.dumps(x, default=float))


def panel_by_id(doc, pid):
    return next((p for p in doc.get("panels") or [] if p["id"] == pid), None)


def panels_of(doc, kind):
    """The panels of a kind, in reading order."""
    return sorted((p for p in doc.get("panels") or [] if p["kind"] == kind),
                  key=lambda p: _cell(p)[:2])


def places(doc, p):
    """Panel p's layer items, as figdraw.panel_layers counts them (a reference to a shared
    layer no longer there is not counted)."""
    have = doc.get("layers") or {}
    return [x for x in p.get("layers") or [] if not figdraw.is_ref(x) or x["ref"] in have]


def overrides(item):
    """What a panel's layer item changes of its shared layer (a layer of its own: nothing)."""
    return item.get("over") or {} if figdraw.is_ref(item) else {}
