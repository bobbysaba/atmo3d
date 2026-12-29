"""Changes to time series and profiles, and a panel of them per run."""

import copy
import json

from .. import draw as figdraw
from ..spec.sections import describe as section_words
from .base import panels_of, places
from .layers import add_own, _follow_series
from .runs import _moved, run_index


def add_series(p, lay):
    """A series on top of panel p's own (time-height: the panel takes its run)."""
    add_own(p, lay)
    _follow_series(p)


def series_per_run(doc, p, j):
    """Series j of a time-series panel, a card per run in the panel, each in its run's colour:
    a series of several runs (or every run) splits; of one, a copy for each other run (a run
    with the same series there already is skipped).  Returns how many there are new."""
    items = places(doc, p)
    lay = items[j]
    view = dict(runs=doc.get("runs") or [])
    ids = [r["id"] for r in doc.get("runs") or []]

    def of_run(rid, **more):
        return dict(copy.deepcopy(lay), runs=[rid], color=figdraw.run_color(
            view, run_index(doc, rid)), **more)

    at = p["layers"].index(lay)
    mine = lay.get("runs")
    if mine is None or len(mine) > 1:
        runs = mine or ids
        if len(runs) < 2:
            return 0
        p["layers"][at:at + 1] = [of_run(rid, ens="") for rid in runs]
        return len(runs)
    recipe = json.dumps(lay.get("recipe"), sort_keys=True, default=float)
    have = {(x["runs"][0] if x.get("runs") else None,
             json.dumps(x.get("recipe"), sort_keys=True, default=float)) for x in items}
    new = [of_run(rid) for rid in ids if rid != mine[0] and (rid, recipe) not in have]
    p["layers"][at + 1:at + 1] = new
    return len(new)


def profile_per_run(doc, p, j):
    """Profile j of a panel, an entry per run in the panel, at the same time since each run's time
    zero: of several runs (or every run), it splits, each in its run's colour; of one, a copy for
    each other run, coloured automatically (a run with the same profile there already is
    skipped).  Returns how many are new."""
    items = places(doc, p)
    lay = items[j]
    view = dict(runs=doc.get("runs") or [])
    ids = [r["id"] for r in doc.get("runs") or []]
    mine = lay.get("runs")

    def moved(rid, a, **more):
        out = dict(copy.deepcopy(lay), run=rid, runs=[rid], **more)
        for key in ("time_s", "time_s1"):
            if out.get(key) is not None:
                out[key] = _moved(doc, float(lay[key]), a, rid)
        return out

    at = p["layers"].index(lay)
    if mine is None or len(mine) > 1:
        runs = mine or ids
        if len(runs) < 2:
            return 0
        p["layers"][at:at + 1] = [moved(rid, runs[0], ens="", color=figdraw.run_color(
            view, run_index(doc, rid))) for rid in runs]
        return len(runs)

    def what(x):
        return (x["runs"][0] if x.get("runs") else None, x.get("time_s"), x.get("time_s1"),
                json.dumps(x.get("recipe"), sort_keys=True, default=float))

    have = {what(x) for x in items}
    new = [moved(rid, mine[0], label="", color="") for rid in ids if rid != mine[0]]
    new = [x for x in new if what(x) not in have]
    p["layers"][at + 1:at + 1] = new
    return len(new)


def entry_titles(doc, kind):
    """Titles of a kind's panels from what each shows: a cross-section's
    section (with several runs: its run first), a time-height panel's run and series, a time
    series panel's labels.  Titles that name the runs turn the run labels off."""
    mine = panels_of(doc, kind)
    names = {r["id"]: r.get("label") or str(r.get("path", "")).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
             for r in doc.get("runs") or []}
    many = kind == "th" or (kind == "xsec" and len({p.get("run") for p in mine}) > 1)
    for p in mine:
        lays = figdraw.panel_layers(doc, p)
        if kind == "xsec":
            sec = (doc.get("sections") or {}).get(p.get("section")) or {}
            words = [sec.get("label") or section_words(sec)]
        elif kind == "th":
            words = [lays[0][1].get("label", "")] if lays else []
        else:
            words = [" / ".join(dict.fromkeys(x for x in (lay.get("label", "")
                                                          for _, lay in lays) if x))]
        if many and lays is not None and p.get("run") in names:
            words.insert(0, names[p["run"]])
        p["title"] = " – ".join(w for w in words if w)
    if many:
        style = doc.setdefault("style", {})
        style["run_label"] = dict(style.get("run_label") or {}, on=False)
