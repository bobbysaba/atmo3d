"""A 3D scene's settings: the kind's, and what one panel has of its own."""

import copy

from .. import draw as figdraw
from ..spec.arrays import scene3d_of
from .base import panel_by_id, panels_of

SCENE_START_AXES = dict(xlabel="", ylabel="", ticklabels="all", equal=False)  # (as from_3d's)


def scene_kind_block(doc):
    """The scene settings all 3D scenes share, as the document holds them."""
    return ((doc.get("kinds") or {}).get("scene") or {}).get("scene3d") or {}


def scene_own(doc, pid):
    """The scene settings panel pid has of its own, as the document holds them."""
    return (panel_by_id(doc, pid).get("opts") or {}).get("scene3d") or {}


def scene_block(doc, pid=None):
    """A panel's whole scene block, with the defaults, or the kind's (pid None)."""
    own = {} if pid is None else scene_own(doc, pid)
    return scene3d_of(dict(scene3d={**scene_kind_block(doc), **own}))


def scene_kind_write(doc, key, value):
    k = doc.setdefault("kinds", {}).setdefault("scene", {})
    k["scene3d"] = dict(k.get("scene3d") or {}, **{key: value})


def write_scene(doc, pid, key, value):
    """A scene setting (a key of the block, whole) on panel pid, or all scenes (pid None).  The
    only scene's goes to the kind unless it holds that setting itself: there is nothing to differ
    from, and what reads the kind's block keeps working."""
    if pid is None or (key not in scene_own(doc, pid) and len(panels_of(doc, "scene")) < 2):
        scene_kind_write(doc, key, value)
        return
    opts = panel_by_id(doc, pid).setdefault("opts", {})
    opts["scene3d"] = dict(opts.get("scene3d") or {}, **{key: value})


def scene_take_back(doc, pid, key):
    """Panel pid's own setting gone: it has all scenes' again."""
    p = panel_by_id(doc, pid)
    opts = p.get("opts") or {}
    own = dict(opts.get("scene3d") or {})
    own.pop(key, None)
    if own:
        opts["scene3d"] = own
    else:
        opts.pop("scene3d", None)
    if not opts:
        p.pop("opts", None)


def _new_panel(doc, pid, like, kind):
    """A panel drawing the shared layers `like` does, with nothing different; its own
    layers copied (no `like`: every shared layer)."""
    if like is None:
        layers = [dict(ref=i, over={}) for i in doc.get("layers") or {}]
        return dict(id=pid, kind=kind, run=None, time_s=None, title="", layers=layers, insets=[])
    layers = [dict(ref=x["ref"], over={}) if figdraw.is_ref(x) else copy.deepcopy(x)
              for x in like.get("layers") or []]
    out = {k: copy.deepcopy(v) for k, v in like.items()
           if k not in ("layers", "z", "zmode", "title", "rowlabel", "letter", "insets")}
    out.update(id=pid, layers=layers, title="", insets=[])
    return out
