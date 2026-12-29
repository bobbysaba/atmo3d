"""What a new panel, and a new entry of one, starts with.

`shell` is what the Figures service says of the figure and of Explore (api/studio.py): doc, fields, time_opts(k), ed.run, ed.fields,
ed.viewer_scene(), v.t, v.fixes, v.view."""

from ...core import series as ser, vectors
from .. import schema as S, spec as fg
from ..draw.base import _cell
from ..kinds import KINDS
from . import docedit as de
from ..spec.doc import KIND_KEYS
from ..times import _nearest_t
from . import lines

SERIES = ("th", "line")
# (the kinds a panel can be)
ADDABLE = ("plan", "sounding", "xsec", "th", "line", "dist", "profile", "joint", "azim", "table",
           "scene")


def moment_of(p):
    """The run and time panel p shows: its own, else its first entry's that has them."""
    items = [p, *(p.get("layers") or [])]
    return (next((x["run"] for x in items if x.get("run") is not None), None),
            next((x["time_s"] for x in items if x.get("time_s") is not None), None))


def to_moment(p, run, time_s):
    """New panel p, and its entries, show that run and time, where they have one."""
    for x in (p, *(p.get("layers") or [])):
        if run is not None and x.get("run") is not None:
            x["run"] = run
        if time_s is not None and x.get("time_s") is not None:
            x["time_s"] = time_s


def own_run(shell):
    """The run new panels start with: the open one, if in the figure, else the first."""
    runs = shell.doc["runs"]
    here = shell.ed.run.path
    return next((r["id"] for r in runs if r["path"] == here), runs[0]["id"])


def shown_time(shell, rid):
    """The time Explore shows, as the nearest output of run rid."""
    times = list(shell.time_opts(de.run_index(shell.doc, rid)).values())
    now = float(shell.ed.run.times[shell.v.t])
    return _nearest_t(times, now) if times else now


# ------------------------------------------------------------ what a new entry is
def has_track(shell):
    # ("viewer": Explore's own fixes, which are counted first)
    return bool(shell.v.fixes) or any(r.get("track") not in (None, "", "viewer") or fg.frozen(r)
                                      for r in shell.doc["runs"])


def new_recipe(shell):
    """A new series' recipe: max w in 0–10 km near the storm (the whole domain without a
    track), as for updraft time-height plots."""
    F = shell.fields
    field = F.role("w") or next(iter(F.defs))
    return ser.normalize(dict(field=field, vmode="layer", z0=0.0, z1=10.0,
                              region="track" if has_track(shell) else "domain", radius=5.0,
                              offset=(0.0, 0.0), reduce="max"))


def new_dist_recipe(shell):
    """w over the whole domain at 1 km."""
    F = shell.fields
    field = F.role("w") or next(iter(F.defs))
    return dict(field=field, vmode="height", z=1.0, region="domain")


def new_joint_recipe(shell):
    """Vertical vorticity against w (the Distribution tool's last field and place, if it has
    any) over the whole domain at 1 km."""
    r = new_dist_recipe(shell)
    zv = shell.fields.role("zvort")
    r["yfield"] = zv if zv and r["field"] != zv else r["field"]
    return r


def new_azim_recipe(shell):
    """w around the tracked storm, else around the middle of the map's view; the whole ring out
    to 20 km, 0-15 km."""
    F = shell.fields
    field = F.role("w") or next(
        (k for k, d in F.defs.items() if d.ndim == 3), next(iter(F.defs)))
    x0, x1, y0, y1 = (float(v) for v in shell.v.view)
    return dict(field=field, center="track" if has_track(shell) else "point",
                point=(0.5 * (x0 + x1), 0.5 * (y0 + y1)))


def new_sounding(shell, where=None):
    """A sounding at the shown time in the open run: at the storm, or `where`."""
    rid = own_run(shell)
    e = fg.sounding_defaults(0, shown_time(shell, rid), where)
    e.pop("panel", None)
    return dict(e, type="sounding", run=rid)


def _count(shell, kind):
    """How many entries the figure's panels of a kind have (a new one's colour goes by it)."""
    return sum(len(p.get("layers") or []) for p in de.panels_of(shell.doc, kind))


def _last(shell, kind):
    """The kind's last entry in reading order (None: it has none)."""
    for p in reversed(de.panels_of(shell.doc, kind)):
        if p.get("layers"):
            return de.plain(p["layers"][-1])
    return None


def _start(shell):
    """(place of the run a new entry is of, its id, the shown time in that run)."""
    rid = own_run(shell)
    return de.run_index(shell.doc, rid), rid, shown_time(shell, rid)


def _as_doc(shell, kind, e):
    """An entry as the defaults give it (runs by place) as the document holds it."""
    e = de.from_card(shell.doc, de.plain(e))
    e.pop("panel", None)
    e["type"] = kind
    return e


def series_entry(shell, kind, recipe):
    """A new series of a recipe: of every run; time-height: of the open run."""
    e = fg.series_defaults(shell.fields, recipe, _count(shell, "line"))
    e.pop("panel", None)
    e["type"] = "series"
    if kind == "th":
        e.update(on=True, runs=[own_run(shell)])
    return e


def new_entry(shell, kind):
    """A new entry of a kind."""
    if kind == "sounding":
        x0, x1, y0, y1 = (float(v) for v in shell.v.view)  # (no storm to be at: the middle)
        return new_sounding(shell, None if has_track(shell) else dict(
            kind="pt", x=0.5 * (x0 + x1), y=0.5 * (y0 + y1), avg=0.0))
    if kind in SERIES:
        return series_entry(shell, kind, new_recipe(shell))
    if kind == "table":  # (the kind's last, else sounding values at the storm, or the domain's)
        last = _last(shell, kind)
        if last:
            return last
        k, _, ts = _start(shell)
        where = dict(kind="trk" if has_track(shell) else "mean", x=0.0, y=0.0, avg=0.0)
        return _as_doc(shell, kind, fg.tbl_defaults(new_dist_recipe(shell), k, ts, where))
    k, _, ts = _start(shell)
    n = _count(shell, kind)
    if kind == "dist":
        return _as_doc(shell, kind, fg.dist_defaults(new_dist_recipe(shell), k, ts, n))
    if kind == "profile":
        return _as_doc(shell, kind, fg.profile_defaults(new_recipe(shell), k, ts, n))
    if kind == "joint":
        return _as_doc(shell, kind, fg.joint_defaults(new_joint_recipe(shell), k, ts, n))
    last = _last(shell, kind)  # (azim: the last one's recipe)
    recipe = last["recipe"] if last else new_azim_recipe(shell)
    return _as_doc(shell, kind, fg.azim_defaults(recipe, k, ts, n))


def first_entries(shell, kind):
    """A new panel's entries (series: none; nothing is computed until one is added)."""
    return [] if kind in SERIES else [new_entry(shell, kind)]


def scene_item(name, item):
    """A new item of a 3D scene's list `name` with every setting its rows have (a vector's reference
    length: its vector's)."""
    out = dict(item)
    for r in S.ROWS:
        if r.writer == "scene" and r.key.startswith(f"look.scene3d.{name}[]."):
            k = r.key.rsplit(".", 1)[1]
            if k not in out and r.default is not S.KEEP:
                out[k] = r.default
    out.setdefault("on", True)
    if name == "vecs":
        q = out.get("q") or "wind"
        if q not in vectors.VECTORS:
            q = next(iter(vectors.VECTORS))
        out["q"] = q
        out["ref"] = float(out.get("ref") or vectors.VECTORS[q].ref)
    return out


# ------------------------------------------------------------ a new panel
def maker(shell, kind, spec=None):
    """make(doc, cell): a new panel of a kind at a cell, as Explore stands now (spec: a
    new figure's settings, else default_spec's)."""
    spec = spec or fg.default_spec(shell.ed.run, shell.ed.fields, shell.v.t)
    rid = own_run(shell)
    ts = shown_time(shell, rid)
    scene3d = shell.ed.viewer_scene() if kind == "scene" else None

    def make(d, at):
        start = {k: spec[k] for k in KIND_KEYS[kind] if k in spec}
        if kind == "scene":  # (the first shows what the 3D workspace does; seed_kind)
            start = dict(axes=dict(start.get("axes") or {}, **de.SCENE_START_AXES),
                         scene3d=scene3d)
        de.seed_kind(d, kind, start, KINDS[kind].labels)
        # (the first plan view or section of a figure with no layers draws nothing yet:
        # what it shows is the user's to add)
        if kind == "plan":
            p = de.plan_panel(d, at, rid, ts, (), fg.card_section(spec["sections"][0]))
        elif kind == "xsec":
            p = de.xsec_panel(d, at, rid, ts, (), fg.card_section(spec["sections"][0]))
        elif kind == "scene":
            p = de.add_panel(d, kind, at, run=rid, time_s=ts)
        else:
            p = de.add_panel(d, kind, at, first_entries(shell, kind))
        present = {KINDS[q["kind"]] for q in d["panels"]} | {KINDS[k] for k in ADDABLE}
        de.label_places(d, p, KINDS[kind], present)
        return p

    return make


def beside(d, kind, at, make):
    """A new panel of a kind at cell `at`: a copy of its neighbour in the row or column
    (what the grid varies taken from its own row and column), else as make() starts it.
    Other kinds than plan views and cross-sections (their entries are each panel's own,
    their lists): as make() starts them."""
    p = lines.copy_from(d, kind, at) if kind in lines.COPIED else None
    return make(d, at) if p is None else p


def replace(d, pid, make):
    """Panel pid becomes a new one, in the cells it holds and at the run and time it shows."""
    old = de.panel_by_id(d, pid)
    cell, moment = list(_cell(old)), moment_of(old)
    de.remove_panel(d, pid)
    p = make(d, cell[:2])
    p["cell"] = cell
    to_moment(p, *moment)
    return p
