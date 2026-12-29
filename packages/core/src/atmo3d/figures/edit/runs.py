"""The runs of a layer, a run taken out of the figure, and a run's time zero."""

import copy

from .. import draw as figdraw
from ..draw.base import _cell
from .base import OFF_GRID
from .layers import _follow_series
from .panels import remove_panel


# ------------------------------------------------------------ runs of a layer
def to_card(doc, lay):
    """Layer lay (run ids) as a card takes it: runs as their places in the figure."""
    at = {r["id"]: k for k, r in enumerate(doc.get("runs") or [])}
    n = len(at)
    return figdraw.run_ids(copy.deepcopy(lay), lambda v: at.get(v, n))


def from_card(doc, lay):
    """What a card collected (runs as places) with run ids."""
    runs = doc.get("runs") or []
    return figdraw.run_ids(copy.deepcopy(lay), lambda k: runs[int(k)]["id"]
                           if 0 <= int(k) < len(runs) else "gone")


def run_index(doc, rid):
    return next((k for k, r in enumerate(doc.get("runs") or []) if r["id"] == rid), 0)


def new_run_id(doc):
    ids = {r["id"] for r in doc.get("runs") or []}
    n = len(ids)
    while f"r{n}" in ids:
        n += 1
    return f"r{n}"


def _lose_run(item, rid):
    """Item (a layer, or what a panel changes of one) no longer naming run rid.  False: it is of
    that run alone, or a difference from it, so it has nothing left to draw."""
    if item.get("run") == rid:
        return False
    if isinstance(item.get("minus"), dict) and item["minus"].get("run") == rid:
        return False
    if rid in (item.get("runs") or []):
        item["runs"] = [v for v in item["runs"] if v != rid]
        if not item["runs"]:
            return False
    ens = item.get("ens")
    if isinstance(ens, dict) and rid in (ens.get("runs") or []):
        item["ens"] = dict(ens, runs=[v for v in ens["runs"] if v != rid])
        if not item["ens"]["runs"]:
            return False
    return True


def _by_run_place(item, k):
    """A layer's hand edits and added points are held by the run's place (spec/panels
    apply_edits): run k's go, and those of the runs after it move with it."""
    for key in ("edits", "added"):
        if item.get(key):
            item[key] = {str(int(n) - (int(n) > k)): v for n, v in item[key].items()
                         if int(n) != k}
            if not item[key]:
                del item[key]


def remove_run(doc, rid):
    """A run out of the figure, with what is of that run alone: its panels, and layers elsewhere
    of it or a difference from it.  Layers of several runs keep the others; a panel with its
    run elsewhere keeps its other layers, and goes when it had only those layers and no run.
    Returns the ids of the panels gone (the figure's, not those set aside)."""
    k = run_index(doc, rid)
    doc["runs"] = [r for r in doc["runs"] if r["id"] != rid]
    shared = doc.get("layers") or {}
    for lid in [lid for lid, lay in shared.items() if not _lose_run(lay, rid)]:
        del shared[lid]

    def stays(item):
        if figdraw.is_ref(item):
            return item["ref"] in shared and _lose_run(item.get("over") or {}, rid)
        return _lose_run(item, rid)

    def of_the_run(p):
        if p.get("run") == rid:
            return True
        had = bool(p.get("layers"))
        p["layers"] = [x for x in p.get("layers") or [] if stays(x)]
        for ins in p.get("insets") or []:
            if ins.get("layers") is not None:
                ins["layers"] = [x for x in ins["layers"] if stays(x)]
        _follow_series(p)
        return had and not p["layers"] and p.get("run") is None

    gone = [p["id"] for p in doc.get("panels") or [] if of_the_run(p)]
    for pid in gone:
        remove_panel(doc, pid)
    if doc.get(OFF_GRID):
        doc[OFF_GRID] = [p for p in doc[OFF_GRID] if not of_the_run(p)]
        if not doc[OFF_GRID]:
            del doc[OFF_GRID]
    for lay in shared.values():
        _by_run_place(lay, k)
    for p in [*(doc.get("panels") or []), *(doc.get(OFF_GRID) or [])]:
        for item in p.get("layers") or []:
            _by_run_place(item, k)
    return gone


def panels_of_run(doc, rid):
    """The ids of the panels remove_run would take with run rid."""
    return remove_run(copy.deepcopy(doc), rid)


# ------------------------------------------------------------ time zero
def _moved(doc, ts, a, b):
    """Model time (s) in run b of the moment ts is in run a (their ids)."""
    return figdraw.moved_time(dict(runs=doc.get("runs") or []), ts, run_index(doc, a),
                              run_index(doc, b))


def set_t0(doc, rid, t0_min):
    """A run's time zero (min).  Each panel stays at the moment it showed: times stay in the
    run of the first panel with a time (the figure's reference), and move in the others, by
    the difference, so runs lined up stay lined up; a figure of one run only relabels.  Runs
    paired by output number: time zero doesn't pair them, so no time moves."""
    run = next(r for r in doc["runs"] if r["id"] == rid)
    dt = 60.0 * (float(t0_min or 0.0) - float(run.get("t0_min") or 0.0))
    run["t0_min"] = float(t0_min or 0.0)
    if not dt or run.get("outputs_s"):
        return
    ordered = sorted(doc.get("panels") or [], key=lambda p: _cell(p)[:2])
    _keep_moment([p for p in ordered if p.get("time_s") is not None and p.get("run") is not None],
                 rid, dt)
    for kind in dict.fromkeys(p["kind"] for p in ordered):
        if kind not in ("line", "th"):  # (a series has no one time)
            # (a profile of your own has no time; a table's times are its first run's, as
            # the other runs' follow by time zero: both stay)
            _keep_moment([x for p in ordered if p["kind"] == kind for x in p.get("layers") or []
                          if not figdraw.is_ref(x) and x.get("time_s") is not None
                          and x.get("run") is not None and x.get("source") != "table"], rid, dt)


def _keep_moment(timed, rid, dt):
    """Items with a run and time (one list: a kind's soundings, say, or the panels) stay at
    the moment they showed when run rid's time zero moves by dt s: measured from the first
    one's run, whose items stay."""
    if not timed:
        return
    ref = timed[0]["run"]
    for x in timed:
        if x["run"] != ref:
            for key in ("time_s", "time_s1"):
                if x.get(key) is not None:
                    if rid == ref:
                        x[key] = float(x[key]) - dt
                    elif x["run"] == rid:
                        x[key] = float(x[key]) + dt
