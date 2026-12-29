"""Changes to layers: a layer's settings, shared layers, a panel's own, and a panel's height.

Layers are named by id (shared) or by place in their panel (j, as figdraw.panel_layers counts
them), so nothing is renumbered when one moves or goes."""

import copy

from .. import draw as figdraw
from .base import HEIGHT_KEYS, MISSING, overrides, panels_of, places, plain


# ------------------------------------------------------------ writing a layer's settings
def write_shared(doc, lid, changes):
    """Keys changed on a shared layer (MISSING: it no longer has them).  A panel's override
    of a key stays: it wins when the panel is drawn."""
    lay = doc["layers"][lid]
    for k, v in changes.items():
        if v is MISSING:
            lay.pop(k, None)
        else:
            lay[k] = v
    apply_heights(doc)


def write_panel(doc, p, j, changes):
    """Keys changed on layer j of panel p: into its overrides (a value back at the shared
    layer's: no longer an override), or a layer of its own as they are."""
    item = places(doc, p)[j]
    if not figdraw.is_ref(item):
        for k, v in changes.items():
            if v is MISSING:
                item.pop(k, None)
            else:
                item[k] = v
    else:
        shared = doc["layers"][item["ref"]]
        over = item.setdefault("over", {})
        for k, v in changes.items():
            if v is MISSING:  # (the shared layer has it: the panel says none)
                if k in shared:
                    over[k] = None
                else:
                    over.pop(k, None)
            elif k in shared and plain(shared[k]) == plain(v):
                over.pop(k, None)
            else:
                over[k] = v
    apply_heights(doc, [p])
    _follow_series(p)


def _panels_draw(doc, lid):
    """Whether a panel, or an inset of one, draws shared layer lid."""
    return any(x.get("ref") == lid for q in doc["panels"]
               for x in [*(q.get("layers") or []), *figdraw.inset_items(q)])


def clear_over(doc, p, j, key=None):
    """Layer j of panel p back at its shared layer's: one key, or all."""
    item = places(doc, p)[j]
    if not figdraw.is_ref(item):
        return
    if key is None:
        item["over"] = {}
    else:
        (item.get("over") or {}).pop(key, None)
    apply_heights(doc, [p])


BAR_KEYS = ("cbar_label", "cbar_ticks", "extend")  # (a bar's: in its panel's Colorbar section)


def differing(doc, lid, kind):
    """{panel id: the keys it has otherwise than shared layer lid}: a panel's own height and
    whether it draws the layer don't count."""
    out = {}
    for p in panels_of(doc, kind):
        own = p.get("z") is not None
        for item in places(doc, p):
            if item.get("ref") == lid:
                keys = [k for k in overrides(item)
                        if k != "on" and k not in BAR_KEYS and not (own and k in HEIGHT_KEYS)]
                if keys:
                    out[p["id"]] = keys
    return out


def clear_shared_over(doc, lid, kind):
    """No panel of a kind differs from shared layer lid any more (what draws it stays)."""
    for p in panels_of(doc, kind):
        for item in places(doc, p):
            if item.get("ref") == lid:
                on = overrides(item).get("on", MISSING)
                item["over"] = {} if on is MISSING else dict(on=on)
    apply_heights(doc)


# ------------------------------------------------------------ shared layers
def new_layer_id(doc):
    have = doc.get("layers") or {}
    n = len(have)
    while f"l{n}" in have:
        n += 1
    return f"l{n}"


def shared_ids(doc, kind):
    """The ids of the shared layers a kind's panels draw, in drawing order (the document's,
    but for those it doesn't list)."""
    used = {x["ref"] for p in panels_of(doc, kind) for x in places(doc, p) if figdraw.is_ref(x)}
    return [i for i in doc.get("layers") or {} if i in used]


def add_shared(doc, kind, lay):
    """A new shared layer on top in every panel of a kind.  Returns its id."""
    lid = new_layer_id(doc)
    doc.setdefault("layers", {})[lid] = lay
    for p in panels_of(doc, kind):
        p.setdefault("layers", []).append(dict(ref=lid, over={}))
    apply_heights(doc)
    return lid


def copy_shared(doc, kind, lid):
    """A copy of a shared layer just above it, in each panel of a kind drawing it, each with
    what differed there.  Returns its id."""
    new = new_layer_id(doc)
    keys = list(doc["layers"])
    keys.insert(keys.index(lid) + 1, new)
    layers = dict(doc["layers"], **{new: copy.deepcopy(doc["layers"][lid])})
    doc["layers"] = {k: layers[k] for k in keys}
    for p in panels_of(doc, kind):
        for at, item in enumerate(p["layers"]):
            if item.get("ref") == lid:
                p["layers"].insert(at + 1, dict(ref=new, over=copy.deepcopy(overrides(item))))
                break
    return new


def remove_shared(doc, kind, lid):
    """A shared layer out of a kind's panels (out of the document when no panel draws it)."""
    for p in panels_of(doc, kind):
        p["layers"] = [x for x in p.get("layers") or [] if x.get("ref") != lid]
        for ins in p.get("insets") or []:
            if ins.get("layers") is not None:
                ins["layers"] = [x for x in ins["layers"] if x.get("ref") != lid]
    if not _panels_draw(doc, lid):
        doc["layers"].pop(lid, None)


def move_shared(doc, kind, lid, d):
    """A shared layer d places later (on top) or earlier among a kind's shared layers: in the
    document and in each of its panels, where layers of a panel's own stay in their places."""
    order = shared_ids(doc, kind)
    i = order.index(lid)
    j = min(max(i + d, 0), len(order) - 1)
    if i == j:
        return
    order[i], order[j] = order[j], order[i]
    rest = iter(order)
    keys = [next(rest) if k in order else k for k in doc["layers"]]
    doc["layers"] = {k: doc["layers"][k] for k in keys}
    rank = {k: n for n, k in enumerate(order)}
    for p in panels_of(doc, kind):
        at = [n for n, x in enumerate(p["layers"]) if x.get("ref") in rank]
        items = sorted((p["layers"][n] for n in at), key=lambda x: rank[x["ref"]])
        for n, item in zip(at, items):
            p["layers"][n] = item


def in_panel(doc, p, lid, on):
    """Whether panel p draws shared layer lid.  Not yet among its layers: added on top of its
    shared ones; dropped: it stays among them, off, so what differs there is kept."""
    item = next((x for x in p.setdefault("layers", []) if x.get("ref") == lid), None)
    if item is not None:
        over = item.setdefault("over", {})
        if on:
            over.pop("on", None)
            if doc["layers"][lid].get("on", True) is False:
                over["on"] = True
        else:
            over["on"] = False
        return
    if on:
        last = max((n for n, x in enumerate(p["layers"]) if figdraw.is_ref(x)), default=-1)
        p["layers"].insert(last + 1, dict(ref=lid, over={}))
        apply_heights(doc, [p])


def draws(doc, p, lid):
    """Whether panel p draws shared layer lid."""
    item = next((x for x in p.get("layers") or [] if x.get("ref") == lid), None)
    if item is None:
        return False
    return overrides(item).get("on", doc["layers"][lid].get("on", True)) is not False


# ------------------------------------------------------------ layers of a panel
def add_own(p, lay):
    """A layer of panel p alone, on top."""
    p.setdefault("layers", []).append(lay)


def copy_in_panel(doc, p, j):
    """A copy of layer j of panel p just above it: a layer of its own, as the panel draws
    it."""
    lay = figdraw.panel_layers(doc, p)[j][1]
    at = p["layers"].index(places(doc, p)[j])
    p["layers"].insert(at + 1, lay)


def remove_in_panel(doc, p, j):
    """Layer j out of panel p (a shared one no panel draws any more: out of the document)."""
    item = places(doc, p)[j]
    p["layers"].remove(item)
    lid = item.get("ref")
    if lid is not None and not _panels_draw(doc, lid):
        doc["layers"].pop(lid, None)
    _follow_series(p)


def move_in_panel(doc, p, j, d):
    """Layer j of panel p d places later or earlier in this panel alone.  Returns its new
    place."""
    items = places(doc, p)
    k = min(max(j + d, 0), len(items) - 1)
    a, b = p["layers"].index(items[j]), p["layers"].index(items[k])
    p["layers"][a], p["layers"][b] = p["layers"][b], p["layers"][a]
    return k


# ------------------------------------------------------------ a panel's height
def _at_height(lay, level):
    """Whether a panel's height reaches layer lay (figdraw.spec_layers)."""
    if lay.get("z_fixed") or "z" not in lay:
        return False
    mode = lay.get("mode", "height")
    if level:
        return lay["type"] == "vectors" or mode in ("height", "level")
    return lay["type"] == "vectors" or mode == "height"


def _set_keys(doc, item, vals):
    """A panel's layer item takes these keys (a reference: only what differs is kept)."""
    if not figdraw.is_ref(item):
        item.update(vals)
        return
    shared = doc["layers"][item["ref"]]
    over = item.setdefault("over", {})
    for k, v in vals.items():
        if k in shared and shared[k] == v:
            over.pop(k, None)
        else:
            over[k] = v


def apply_heights(doc, panels=None):
    """Panels with a height of their own (p["z"]): their layers at a height take it, as the
    old form's row of heights did.  Layers with "z_fixed" keep theirs: set on the panel's
    layer, its z stays there; on the shared layer, the shared height shows."""
    for p in doc.get("panels") if panels is None else panels:
        if p.get("z") is None or p["kind"] != "plan":
            continue
        z, level = float(p["z"]), p.get("zmode", "height") == "level"
        have = doc.get("layers") or {}
        for item in [*places(doc, p), *(x for x in figdraw.inset_items(p)
                                        if not figdraw.is_ref(x) or x["ref"] in have)]:
            lay = dict(doc["layers"][item["ref"]], **overrides(item)) if figdraw.is_ref(item) else item
            if _at_height(lay, level):
                _set_keys(doc, item, dict(mode="level", z=float(round(z))) if level
                          else dict(z=z))
            elif figdraw.is_ref(item) and lay.get("z_fixed") and not overrides(item).get("z_fixed"):
                overrides(item).pop("z", None)


def set_height(doc, p, z, zmode="height"):
    """Panel p's own height (km; zmode "level": a model level), or none (z None): its layers
    back at theirs."""
    if z is None:
        p.pop("z", None)
        p.pop("zmode", None)
        for item in [*places(doc, p), *figdraw.inset_items(p)]:
            if figdraw.is_ref(item):
                over = overrides(item)
                if not over.get("z_fixed"):
                    over.pop("z", None)
                    over.pop("mode", None)
        return
    p["z"], p["zmode"] = float(z), zmode
    apply_heights(doc, [p])


# ------------------------------------------------------------ a shared layer, other kinds
def other_kinds_with(doc, kind, lid):
    """The panels of other kinds drawing shared layer lid."""
    return [p for p in doc.get("panels") or [] if p["kind"] != kind
            and any(x.get("ref") == lid for x in p.get("layers") or [])]


def split_shared(doc, kind, lid):
    """A kind's panels get a copy of shared layer lid of their own, so changes to it stay among
    them; what differs in a panel stays.  Returns the copy's id."""
    new = new_layer_id(doc)
    keys = list(doc["layers"])
    keys.insert(keys.index(lid) + 1, new)
    layers = dict(doc["layers"], **{new: copy.deepcopy(doc["layers"][lid])})
    doc["layers"] = {k: layers[k] for k in keys}
    for p in panels_of(doc, kind):
        for item in [*(p.get("layers") or []), *figdraw.inset_items(p)]:
            if item.get("ref") == lid:
                item["ref"] = new
    return new


# ------------------------------------------------------------ a time-height panel's run
def _follow_series(p):
    """A time-height panel's run is its series': the one shown (the first), as one_panel reads
    it by the panel's."""
    if p.get("kind") != "th":  # (an inset's layers: no kind, and no run of its own)
        return
    first = next((x for x in p.get("layers") or [] if x.get("source") not in ("table", "parcels")),
                 None)
    if first is None:
        p["run"] = None
    elif first.get("runs"):
        p["run"] = first["runs"][0]
