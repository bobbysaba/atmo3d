"""What a figure's views and layers can take from parcels: the sets a list offers, and the centres a view
can follow."""

import os

from . import choices as C, draw as figdraw
from ..core.services import parcels as P


def parcel_sets(run, pf, lay, own="this layer's"):
    """{label: choice} of a Parcels list: the set of `lay` ("") and the run's saved sets
    ("f:<path>"; none without parcels, pf None)."""
    opts = {f"{lay.get('name') or 'parcels'} ({own})": ""}
    if pf is not None:
        opts |= {f"{os.path.splitext(os.path.basename(p))[0]} (saved)": f"f:{p}"
                 for p in P.list_sets(run.path)}
    return opts


def centres(doc, run, pf):
    """{label: "centre" setting} of what a view can follow: the storm, the parcels drawn in the
    figure, and the run's saved sets."""
    out, sets = {"The tracked storm": dict(C.STORM_CENTRE)}, []
    for p in doc.get("panels") or []:
        sets += [lay for _, lay in figdraw.panel_layers(doc, p) if lay.get("type") == "parcels"]
        sets += ((p.get("opts") or {}).get("scene3d") or {}).get("parcels") or []
    for s in sets:
        if s.get("rule") or s.get("ids"):
            out.setdefault(f"Parcels: {s.get('name') or 'parcels'}", {k: s.get(k) for k in C.STORM_CENTRE})
    for path in P.list_sets(run.path) if pf is not None else []:
        got = parcel_pick(f"f:{path}")
        if got is not None:
            out.setdefault(f"Parcels: {got['name']} (saved)", got)
    return out


def parcel_pick(choice):
    """The set (a layer's name, rule and ids) of choice "f:<path>" of a Parcels list
    (parcel_sets'), or None for a saved set that does not load."""
    try:
        ps = P.ParcelSet.load(choice[2:])
    except (OSError, ValueError, KeyError):
        return None
    return dict(name=ps.name, rule=ps.rule or None,
                ids=None if ps.rule else [int(i) for i in ps.ids])
