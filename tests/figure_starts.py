"""Figures to test on, made with no page: a figure of each kind on the demo run (Figures, the
`ed` fixture), as version-1 specs and as the document made of them, with the data to draw it.

The baseline images (tests/baseline) are drawings of these: a change here changes them."""
import os

from atmo3d.core import series as ser
from atmo3d.figures import batch, draw as figdraw, schema, spec as fg
from atmo3d.figures.edit import docedit as de
from atmo3d.figures.kinds import KINDS
from atmo3d.figures.render import FigureData

STEP = 5  # outputs between a grid's panels, past the times default_spec gives


class Figures:
    """A figure document (doc) of run at output t, its data, and what a test does with them."""

    def __init__(self, run, F, reg, t=1):
        self.run, self.F, self.data = run, F, FigureData(run, F, reg=reg)
        self.panel_data, self.open_run = self.data.panel_data, self.data.open_run
        self.run_fixes = self.data.run_fixes
        self.t, self.doc = 0, None  # (the first figure is of the run's first output)
        self.doc = fg.to_doc(self.default())
        self._sized()
        self.t = t

    def _sized(self):
        de.follow_size(self.doc, self.run, de.kind_size(self.doc))

    # -------------------------------------------------------- the figure held
    def new_form(self, spec):
        """A version-1 spec with what it doesn't name at its default."""
        s = schema.filled(fg.normalize(spec, self.run, self.track()))
        if (s.get("letters") or {}).get("auto"):  # (one panel: no letter)
            s["letters"] = dict(s["letters"], on=figdraw.npanels(s) > 1)
        cb = s["colorbar"]
        if not cb.get("location"):
            s["colorbar"] = dict(cb, location="bottom" if cb.get("orientation", "horizontal")
                                 == "horizontal" else "right")
        for k, r in enumerate(s["runs"]):
            r.setdefault("color", figdraw.RUN_COLORS[k % len(figdraw.RUN_COLORS)])
        return s

    def open(self, spec):
        """The figure is now a new one, of a version-1 spec."""
        self.doc = fg.to_doc(self.new_form(spec))
        self._sized()

    def edit(self, fn):
        """fn(doc), in place, and the figure's size after it."""
        de.apply(self.doc, fn, self.run)

    def style(self, name):
        self.doc = fg.apply_style(self.doc, name)

    def add_run(self, path):
        run = self.open_run(path)[0]
        color = figdraw.RUN_COLORS[len(self.doc["runs"]) % len(figdraw.RUN_COLORS)]
        self.edit(lambda d: d["runs"].append(
            dict(fg.run_entry(run), id=de.new_run_id(d), color=color)))

    def save(self, base, bundle=False):
        """The figure saved as base: its image and spec, or with its script and data too."""
        doc = fg.plain_copy(self.doc)
        data = self.panel_data(doc)
        if bundle:
            return fg.save_bundle(doc, data, base)
        out = fg.bundle_paths(doc, base)
        return dict(image=fg.save_image(doc, data, out["image"]), spec=fg.save_spec(doc, base))

    def load(self, path):
        """Open a saved figure's _spec.json."""
        self.doc = fg.doc_defaults(fg.load_spec(path), self.run, self.F, self.t, self.track())

    def frames(self, spec, step=1, end_s=None):
        return batch.frame_offsets(self.data, spec, step, end_s)

    def gif(self, spec, base, offsets, frames=False):
        """An animation of spec: (its path, frames, frames with an empty panel)."""
        return batch.save_gif(self.data, spec, base, offsets, fps=5.0, dpi=40, frames=frames,
                              say=lambda text: None)

    # -------------------------------------------------------- new ones, as version-1 specs
    def track(self):
        return fg.find_track(self.run.path) or "viewer"

    def _spec(self, t=None):
        """The default figure (2 x 3 in time) at output t, of the runs of the figure held."""
        s = fg.default_spec(self.run, self.F, self.t if t is None else t)
        s["runs"][0]["track"] = self.track()
        if self.doc is not None:
            s["runs"] = [{k: v for k, v in r.items() if k != "id"} for r in self.doc["runs"]]
            s["run"] = [r["path"] for r in s["runs"]].index(self.run.path)
        return s

    def default(self, t=None):
        """_spec over the whole domain."""
        s = self._spec(t)
        s["domain"] = dict(s["domain"], mode="full")
        return s

    def time(self):
        return float(self.run.times[self.t])

    def recipe(self):
        """A series': max w in 0–10 km near the storm."""
        return ser.normalize(dict(field=self.F.role("w"), vmode="layer", z0=0.0, z1=10.0,
                                  region="track", radius=5.0, offset=(0.0, 0.0), reduce="max"))

    def _entries(self, kind, run):
        """The one entry a figure of a kind of entries starts with."""
        w = dict(field=self.F.role("w"), vmode="height", z=1.0, region="domain")
        at = (run, self.time())
        if kind == "sounding":
            return fg.sounding_defaults(*at, dict(kind="trk", x=0.0, y=0.0, avg=0.0), 0)
        if kind == "dist":
            return fg.dist_defaults(w, *at, 0)
        if kind == "profile":
            return fg.profile_defaults(self.recipe(), *at, 0)
        if kind == "joint":
            return fg.joint_defaults(dict(w, yfield=self.F.role("zvort")), *at, 0)
        if kind == "azim":
            return fg.azim_defaults(self.azim_recipe(), *at, 0)
        return fg.tbl_defaults(w, *at, dict(kind="trk", x=0.0, y=0.0, avg=0.0))

    def azim_recipe(self):
        return dict(field=self.F.role("w"), center="track", point=(0.0, 0.0))

    def spec(self, kind="plan", rows=2, cols=3):
        """A figure of rows x cols panels of a kind; plan views step in time, the other kinds
        have an entry a panel."""
        s, k = self.default(), KINDS[kind]
        s["kind"] = kind
        s.update(rows=rows, cols=cols)
        if kind == "plan":
            s["grid"], s["vary"] = dict(rows="none", cols="times", runs=[]), \
                fg.legacy_vary("none", "times")
            s["times_s"] = self._times(s["times_s"], rows * cols)
            s["times"] = [None if t is None else fg.tindex(self.run, t) for t in s["times_s"]]
            return s
        fg.kind_look(s, kind)
        s["grid"] = dict(rows="none", cols="none", runs=[])
        if kind == "th":
            s["runs_as"] = "cards"
        elif kind == "xsec":
            e = fg.section_defaults(run=s["run"], time_s=self.time(), pos="storm")
            s["sections"] = [dict(e, orient="xy"[i % 2], panel=i) for i in range(rows * cols)]
        elif k.entries:
            s[k.entries] = [dict(self._entries(kind, s["run"]), panel=i)
                            for i in range(rows * cols)]
        return s

    def _times(self, times, n):
        """n times: those given, then on every STEP outputs (None past the run's end)."""
        out, tl = list(times[:n]), [float(t) for t in self.run.times]
        while len(out) < n:
            q = tl.index(out[-1]) + STEP if out and out[-1] is not None else len(tl)
            out.append(tl[q] if q < len(tl) else None)
        while out and out[-1] is None:
            out.pop()
        return out

    def series_spec(self):
        """A time-height panel of the recipe for each run."""
        s, e = self._spec(), fg.series_defaults(self.F, self.recipe())
        nr = len(s["runs"])
        s.update(kind="th", series=[e], runs_as="cols", vary="time", rows=1, cols=nr,
                 layers=[lay for lay in s["layers"] if lay["type"] != "vectors"],
                 size=[5.0 * nr + 1.0, 3.5],
                 titles=[f"{r['label']} – {e['label']}" for r in s["runs"]])
        s["axes"] = dict(s["axes"], xlabel="time (min)", ylabel="height (km)",
                         ticklabels="outer", equal=False)
        s["time_label"] = dict(s["time_label"], on=False)
        s["letters"] = dict(s["letters"], loc="upper left")
        s["colorbar"] = dict(s["colorbar"], mode="row", orientation="vertical", shrink=1.0)
        s["run_label"] = dict(s["run_label"], on=False)
        return s

    def sounding_spec(self):
        """One sounding: the storm's, or the domain mean at an output with no storm yet."""
        s, k = self._spec(), KINDS["sounding"]
        track = bool(self.run_fixes(s["runs"][s["run"]], self.run))
        s.update(kind="sounding", rows=1, cols=1, size=[5.5, 5.5], vary="time",
                 soundings=[fg.sounding_defaults(s["run"], self.time(), dict(
                     kind="trk" if track else "mean", x=0.0, y=0.0, avg=0.0))])
        s["axes"] = dict(s["axes"], xlabel="temperature (°C)", ylabel="pressure (hPa)",
                         ticklabels="all", equal=False)
        s["colorbar"] = dict(s["colorbar"], mode="none")
        s["letters"] = dict(s["letters"], on=False, loc=k.letter_at)
        s["time_label"] = dict(s["time_label"], loc=k.time_at)
        return s

    def dist_spec(self):
        """One histogram, of w at 1 km."""
        s = self._spec()
        s.update(kind="dist", rows=1, cols=1, size=[5.5, 3.9], vary="time",
                 dists=[self._entries("dist", s["run"])])
        s["dist"] = dict(s["dist"], plot="hist", norm="count", bins=50, cum="below",
                         whis="tukey", logy=False, xmin=None, xmax=None)
        s["axes"] = dict(s["axes"], xlabel="", ylabel="", ticklabels="all", equal=False)
        s["colorbar"] = dict(s["colorbar"], mode="none")
        s["letters"] = dict(s["letters"], on=False, loc="above left")
        s["time_label"] = dict(s["time_label"], loc="upper left")
        s["run_label"] = dict(s["run_label"], on=False)
        return s


def comparison(ed, other, field, times, z=1.0):
    """A document of three plan views of a field: the run's, another (Run, Fields)'s, and the
    second minus the first."""
    from atmo3d.figures.schema.fills import minus_colours
    s = ed.spec("plan", 1, 1)
    s["runs"] = [s["runs"][0], fg.run_entry(other[0])]
    doc = fg.to_doc(ed.new_form(s))
    fill = fg.layer_defaults("fill", ed.F, field, z)
    diff = dict(fill, minus=dict(run="r0", grid="refuse"))
    diff.update(minus_colours(diff))
    doc.update(panels=[], layers=dict(l0=fill, l1=diff), size_auto=False, size=[9.0, 3.5],
               grid=dict(rows=1, cols=3))
    for col, (run, t, lay) in enumerate((("r0", times[0], "l0"), ("r1", times[1], "l0"),
                                         ("r1", times[1], "l1"))):
        de.add_panel(doc, "plan", (0, col), [dict(ref=lay, over={})], run=run, time_s=t, z=z,
                     zmode="height")
    return doc


def weak(demo_root):
    """The other demo run's folder."""
    return os.path.join(demo_root, "demo", "supercell_weak")
