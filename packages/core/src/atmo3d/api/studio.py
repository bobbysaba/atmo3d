"""The Figures Studio's service side: the one open figure, its undo steps and its preview.

The document stays here and the browser sends edits (edits.py), so every rule of an edit is
in Python (figures/edit).  Each document has a revision number;
an edit or a preview of an older one is refused (Stale), and the browser asks for the document
again.  Design: DEVELOPING.md, "Figures in v3"."""

import json
import os
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from .. import config
from ..core import userfields
from ..core.catalog import FIELD_NAMES
from ..core.run import Cancelled, carry, reporting, temp_name
from ..figures import draw as figdraw, spec as fg
from ..figures.click import fraction_entry, FRACTION_KINDS, grips
from ..figures.draw.base import ann_on, _cell
from ..figures.draw.marks import ann_now
from ..figures.edit import docedit as de, nodes, places as at_places, scrub, starting
from ..figures.edit.preview import guides, picture
from ..figures.export import AUTOSAVE, saved_base, saved_list
from ..figures.kinds import KINDS
from ..figures.render import FigureData
from ..figures.runs import AllFields
from ..figures.times import _nearest_t
from . import doing
from .exporting import Exporter
from .inspector import At, find, inspect
from .limits import limits
from .sending import put
from .edits import _free, Opening, _panel

HISTORY = 50  # undo steps kept
# The autosave: 2.x's format, in files of its own beside 2.x's (both may be open on a run).
KEPT, KEPT_LAST = "studio.json", "studio_earlier.json"
KIND_LIST = [[KINDS[k].label, k] for k in starting.ADDABLE]


class Stale(Exception):
    """The browser's copy of the figure is not the one here."""


# ------------------------------------------------------------ the figure
class Studio:
    def __init__(self, registry):
        """registry(): a Registry to open the figure's runs through, on Explore's cache."""
        self.registry = registry
        self.lock = threading.RLock()  # (the document; never held while drawing)
        self.drawer = ThreadPoolExecutor(1, thread_name_prefix="atmo3d-studio")  # (3D scenes
        # keep their renderer on the thread that made it)
        self.data = None
        self.doc, self.rev, self.note = None, 0, ""
        self.past, self.future = [], []  # (each a document and where it is saved)
        self.save_as = ""  # (where the figure was last saved, or opened from)
        self.home = None  # (the run its autosave is kept under)
        self.example = True  # (nothing to keep: the example, as it opened)
        self.kept = set()  # (runs this service has autosaved a figure of)
        self.exporter = Exporter(self)
        self.drawn = (0, None, {})  # (revision, time, click.place_map) of the last preview
        self.limits = {}  # ((panel id, x, y or bar, end): the values at both ends, limits._alike) of those that can be typed over)
        self.shown = {}  # (panel id: the area [x0, x1, y0, y1] a plan view shows in it)
        self.origins = {}  # (panel id: where in grid km a plan view's axes start)
        self.pick = None  # (what an edit made: a panel's id, or an inset's negative one)
        self.pick_mark = None  # (the annotation it made or changed)
        self.t = 0  # (the output Explore showed when the figure was opened)
        self.scene = None  # (makes the scene3d settings of Explore's 3D view, during an edit that sent it)
        self.scene_note = ""  # (why a new 3D panel does not show it)
        self._frames = (None, ([], [], 0))
        self._fresh = {}

    def use(self, run, F):
        """The run open in Explore, which the figure's panels of it read through."""
        with self.lock:
            if self.data is None or self.data.run is not run:
                self.data = FigureData(run, F, self.registry(), workers=getattr(run, "workers", None))
                self._fresh = {}

    def _need(self, rev):
        if self.doc is None:
            raise Stale("No figure is open.")
        if rev != self.rev:
            raise Stale("The figure has changed since.")

    def _keep_tracks(self, doc):
        """Every run's track file read into the figure, which stays on those fixes until asked."""
        for r in doc["runs"]:
            if r.get("track") in (None, "", "viewer") or fg.frozen(r):
                continue
            run = self.run(r["path"])
            fixes = run and self.data.track_now(r, run)
            if fixes:
                fg.freeze(r, run, fixes)

    def tracks(self, doc):
        """The storm track each run of the figure is on: whose, and whether its file has changed
        since.  Explore's own the browser compares (points)."""
        out = []
        for r in doc["runs"]:
            f = fg.frozen(r)
            run = self.run(r["path"]) if f or r["path"] == self.data.run.path else None
            if run is None:
                continue
            explore = f is None or f["track"] == "viewer"
            now = {} if explore else self.data.track_now(r, run)
            here = r["path"] == self.data.run.path
            out.append(dict(
                run=r["id"], label=r.get("label") or "", here=here, explore=explore,
                name="" if f is None else f["name"] or " · ".join(
                    x for x in (os.path.basename(f["track"]) if not explore else "Explore's track", f["storm"]) if x),
                points=f["points"] if f and explore and here else [],
                none=f is None and not r.get("track"),
                changed=bool(now) and {t: (round(p["x"], 4), round(p["y"], 4)) for t, p in now.items()}
                != {t: (p["x"], p["y"]) for t, p in fg.frozen_fixes(run, r).items()}))
        return out

    def _put(self, doc, note=""):
        self._keep_tracks(doc)
        self.doc, self.note = doc, note
        self.rev += 1
        if not self.example:
            self._autosave()

    def _autosave(self):
        """Keep the figure for the next service on this run.  The first write moves the last
        service's aside, so a new figure does not lose it."""
        path = self._kept_path(self.home, KEPT)
        tmp = temp_name(path)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict(doc=self._whole(), save_as=self.save_as), f, default=float)
            if self.home not in self.kept and os.path.exists(path):
                os.replace(path, self._kept_path(self.home, KEPT_LAST))
            os.replace(tmp, path)
            self.kept.add(self.home)
        except OSError as e:
            self.note = " ".join(x for x in (self.note, f"Could not autosave this figure: {e}.") if x)

    @staticmethod
    def _kept_path(run_path, name):
        return config.cache_dir("autosave", config.run_key(run_path), name)

    def _earlier(self):
        """The figures left open on this run, last first."""
        run = self.data.run.path
        out = []
        for name, words in ((KEPT, "Last figure"), (KEPT_LAST, "The one before"), (AUTOSAVE, "Last in atmo3d 2.x")):
            if name == KEPT and run in self.kept:  # (the one open now)
                continue
            path = self._kept_path(run, name)
            try:
                when = time.strftime("%d %b %H:%M", time.localtime(os.path.getmtime(path)))
            except OSError:
                continue
            out.append(dict(group="Autosaved", name=f"{words} ({when})", path=path))
        return out

    def _keep(self):
        self.past = [*self.past, (self.doc, self.save_as)][-HISTORY:]
        self.future = []

    # -------------------------------------------------------- opening and changing it
    def _with_scene(self, scene, make):
        """make(), with Explore's 3D view (scene: self.scene) for a new 3D panel to start from."""
        self.scene, self.scene_note = scene, ""
        try:
            return make()
        finally:
            self.scene = None

    def open(self, what, scene=None):
        with self.lock:
            run, F = self.data.run, self.data.F
            t = self.t = min(what.t, len(run.times) - 1)
            track = fg.find_track(run.path) or "viewer"
            try:
                note, save_as = "", ""
                if what.doc is not None or what.path is not None:
                    spec = what.doc
                    if spec is None:
                        with open(config.expand(what.path), encoding="utf-8") as f:
                            spec = json.load(f)
                        save_as = "" if "template" in spec else saved_base(config.expand(what.path))
                    if "version" not in spec and ("doc" in spec or "spec" in spec):  # (an autosave)
                        spec, save_as = spec.get("doc") or spec["spec"], spec.get("save_as") or ""
                    if "template" in spec:
                        spec = fg.from_template(spec, run, t)
                    spec = fg.usable_spec(spec)
                    note = " ".join(
                        [f"The namelist.input of {p} changed since this was saved, so its data may differ."
                         for p in fg.changed_runs(spec)] + [f"{n}." for n in userfields.take_notes()])
                else:
                    spec = fg.default_spec(run, F, t)
                    if track == "viewer":  # (no storm to centre on)
                        spec["domain"] = dict(spec["domain"], mode="full")
                if spec.get("version") == 3:
                    doc = fg.doc_defaults(spec, run, F, t, track)
                else:
                    doc = fg.older_to_doc(spec, run, F, t, track)
                    de.follow_size(doc, run, de.kind_size(doc))
                if what.layout is not None:
                    self._with_scene(scene, lambda: self._lay_out(doc, what.layout, track != "viewer"))
                    note = self.scene_note
                if not doc["panels"]:
                    raise ValueError("This figure has no panels.")
                doc = fg.plain_copy(doc)
            except (KeyError, TypeError, AttributeError, IndexError) as e:
                raise ValueError(f"Could not read this as a figure ({type(e).__name__}: {e}).") from e
            code = doc.get("code") or {}
            if code.get("on") and str(code.get("text") or "").strip():
                doc["code"] = dict(code, on=False)  # (code from a file waits until it is read)
                note += " This figure has code of its own, which is off: read it (Look, Your own code), then turn it on."
            if self.doc is not None:  # (Undo goes back to what was open)
                self._keep()
            self.save_as, self.home = save_as, run.path
            self.example = what.doc is None and what.path is None and what.layout is None
            self._put(doc, note.strip())
            return self.state()

    def change(self, change, scene=None):
        with self.lock:
            self._need(change.rev)
            doc, self.pick, self.pick_mark = fg.plain_copy(self.doc), None, None
            said = self._with_scene(scene, lambda: de.apply(
                doc, lambda d: change.edit.apply(d, self), self.data.run, getattr(change.edit, "taller", True)))
            said = " ".join(x for x in (said, self.scene_note) if x)
            doc = fg.plain_copy(doc)
            if doc != self.doc:
                self._keep()
                self.example = False
                self._put(doc, said)
            return dict(self.state(), pick=self.pick, pick_mark=self.pick_mark)

    def receive(self, piece, sent, needs):
        """A view of Explore's (sending.Sending), made a document of one panel: opened, or put into
        the open figure.  needs: what of the run's track (transfer.track_needed)."""
        piece["panels"][0]["sent"] = "" if sent.view.kind in ("plots", "parcels") else sent.name
        with self.lock:
            if sent.to == "new" or self.doc is None:
                return self.open(Opening(doc=piece, t=sent.view.t))
            piece = fg.usable_spec(fg.plain_copy(piece))  # (adopts its own fields)

            def apply(doc, studio):
                old, cell = None, None
                if sent.to == "add":
                    (rows, cols), one = de.grid_shape(doc), len(doc["panels"]) == 1
                    cell = _free(doc, None if de.free_cells(doc) else "col" if cols <= rows else "row")
                    if one and cell[1]:  # (a panel sent alone is a column wide)
                        doc["size"] = [max(8.0, float(doc["size"][0])), doc["size"][1]]
                else:
                    old = _panel(doc, sent.to)
                studio.pick = put(doc, piece, cell, needs, old)["id"]
            return self.change(SimpleNamespace(rev=self.rev if sent.to == "add" else sent.rev,
                                               edit=SimpleNamespace(apply=apply, taller=sent.to == "add")))

    def place_of(self, pid, frame):
        """Where panel pid is in the preview the browser has (click.place_map's entry)."""
        rev, drawn, place = self.drawn
        if (rev, drawn) != (self.rev, frame):
            raise Stale("Wait for the picture to update, then drag again.")
        if pid not in place:
            raise ValueError("That panel is not in the picture.")
        return place[pid]

    def limit_of(self, pid, axis, end, frame):
        """What self.limits has of an end of an axis or colorbar in the preview the browser has."""
        if self.drawn[:2] != (self.rev, frame):
            raise Stale("Wait for the picture to update, then type it again.")
        if (pid, axis, end) not in self.limits:
            raise ValueError("That cannot be set here.")
        return self.limits[pid, axis, end]

    def time_of(self, pid, frame):
        """The model time (s) panel pid shows at the slider's time `frame` (None: it has none)."""
        p = de.panel_by_id(self.at(frame), pid)
        ts = None if p is None else starting.moment_of(p)[1]
        return None if ts is None else float(ts)

    # -------------------------------------------------------- new panels
    def here(self, doc):
        """What figures/edit/starting.py starts a new panel from (its `shell`).  The time is the figure's own where it shows the open run, else Explore's."""
        run, F = self.data.run, self.data.F
        rid = next((r["id"] for r in doc["runs"] if r["path"] == run.path), None)
        moments = [starting.moment_of(p) for p in nodes.in_order(doc)]
        now = next((ts for r, ts in moments if rid is not None and r == rid and ts is not None), None)
        times = [float(x) for x in run.times]
        t = self.t if now is None else times.index(_nearest_t(times, float(now)))

        def time_opts(k):
            other = self.run(doc["runs"][k]["path"])
            return {} if other is None else dict(enumerate(map(float, other.times)))

        def scene():
            if self.scene and "scene" not in (doc.get("kinds") or {}):  # (later 3D panels look like the first)
                try:
                    return self.scene()
                except ValueError as e:
                    self.scene_note = f"The 3D panel does not show Explore's 3D view: {e}"
            refl = F.role("refl")
            return fg.scene3d_of(dict(scene3d=dict(isos=[dict(
                on=True, var=refl, val=30.0, color="#7dd3fc", op=0.25)] if refl else [])))
        return SimpleNamespace(
            doc=doc, fields=self.fields(doc), time_opts=time_opts,
            ed=SimpleNamespace(run=run, fields=F, viewer_scene=scene),
            v=SimpleNamespace(t=t, fixes=None, view=run.extent))

    def maker(self, doc, kind):
        """starting.maker for this figure (no track: nothing is centred on the storm)."""
        here = self.here(doc)
        spec = fg.default_spec(self.data.run, self.data.F, here.v.t)
        if not starting.has_track(here):
            spec["domain"] = dict(spec["domain"], mode="full")
            spec["sections"][0]["pos"] = "fixed"
        return starting.maker(here, kind, spec)

    def _lay_out(self, doc, layout, tracked):
        """The example's document as a new figure of a layout."""
        cells = [c.cell for c in layout.panels]
        covered = [(r + a, c + b) for r, c, h, w in cells for a in range(h) for b in range(w)]
        rows, cols = max(r + h for r, _, h, _ in cells), max(c + w for _, c, _, w in cells)
        if min(min(c) for c in cells) < 0 or min(min(c[2:]) for c in cells) < 1 or \
                max(rows, cols) > de.MOST_LINES or len(set(covered)) != len(covered):
            raise ValueError("These panels do not fit on a grid.")
        kinds = {c.kind for c in layout.panels}
        doc.update(panels=[], annotations=[], sections={}, suptitle="", grid=dict(rows=rows, cols=cols))
        doc["style"]["colorbar"] = dict(doc["style"].get("colorbar") or {}, mode="auto")
        if not kinds & {"plan", "xsec"}:
            doc["layers"] = {}
        if "plan" not in kinds:
            doc["kinds"].pop("plan", None)
        for one in layout.panels:
            starting_at = self.maker(doc, one.kind)
            starting_at(doc, one.cell[:2])["cell"] = list(one.cell)
        if cols > 2 and len(kinds) > 1:  # (panels too narrow for a letter and a time side by side: above them)
            for p in doc["panels"]:
                de.label_places(doc, p, KINDS["sounding"], KINDS.values())
        why = de.set_shares(doc, "heights", layout.heights)
        if why:
            raise ValueError(why)
        de.letters_in_order(doc)
        doc["size"] = [6.0 if cols == 1 else 8.0, 0.0]
        extent = self.data.run.extent
        maps = 1.0 if tracked else abs(extent[3] - extent[2]) / max(abs(extent[1] - extent[0]), 1e-6)
        shares = layout.heights or [1.0] * rows
        tall = max((maps if p["kind"] == "plan" else KINDS[p["kind"]].shape) * doc["size"][0] * w / cols
                   * sum(shares) / sum(shares[r:r + h]) for p in doc["panels"] for r, _, h, w in [_cell(p)]
                   if p["kind"] == "plan" or "plan" not in kinds)
        doc["size"][1] = round(min(12.0, max(2.5, tall + 0.8)), 2)  # (0.8: the colorbar)
        doc["size_auto"] = True
        de.follow_size(doc, self.data.run)

    def step(self, rev, way):
        with self.lock:
            self._need(rev)
            take, give = (self.past, self.future) if way == "undo" else (self.future, self.past)
            if take:
                give.append((self.doc, self.save_as))
                doc, self.save_as = take.pop()
                self._put(doc)
            return self.state()

    # -------------------------------------------------------- what the page shows
    def run(self, path):
        """A run of the figure's, or None (it cannot be opened: its panels say)."""
        try:
            return self.data.open_run(path)[0]
        except Exception:  # noqa: BLE001
            return None

    def _fields(self, doc):
        return [self.data.open_run(r["path"])[1] for r in doc["runs"]
                if self.run(r["path"]) is not None] or [self.data.F]

    def fields(self, doc):
        """The fields of every run of the figure (the open run's, when none can be opened)."""
        return AllFields(self._fields(doc))

    def field_list(self, doc):
        """The same for the field picker, as Explore's list."""
        from .user_fields import field_list
        return list({f["name"]: f for F in reversed(self._fields(doc)) for f in field_list(F)[0]}.values())

    def fresh(self, kind=None):
        """A new figure's look (of panels of kind; None: the figure's first), which a setting at the
        top goes back to."""
        kind = kind or nodes.in_order(self.doc)[0]["kind"]
        if kind not in self._fresh:
            run = self.data.run
            try:
                self._fresh[kind] = fg.fresh_look(run, self.data.F, 0, kind, tracked=bool(fg.find_track(run.path)))
            except Exception:  # noqa: BLE001  (a kind it can't start: the settings' own defaults)
                self._fresh[kind] = None
        return self._fresh[kind]

    def values(self, rev, panel, layer, run=None):
        """A line's values, for its table (doing.values)."""
        with self.lock:
            self._need(rev)
            p = _panel(self.doc, panel)
            return doing.values(self, self.doc, At(level="panel", kind=p["kind"], pid=panel, layer=layer).where(self.doc), run)

    def inspect(self, rev, **at):
        """The settings at a place (inspector.inspect)."""
        with self.lock:
            self._need(rev)
            return inspect(self, **at)

    def find(self, rev, words, node):
        with self.lock:
            self._need(rev)
            return find(self, words, node)

    def frames(self):
        """(offsets, labels, the saved one's place) the time slider steps through (edit/scrub)."""
        try:
            key = scrub.scrub_key(self.doc)
            if key != self._frames[0] or key is None:
                self._frames = (key, ([], [], 0) if key is None else scrub.scrub_frames(
                    self.doc, lambda p: self.data.open_run(p)[0]))
            return self._frames[1]
        except Exception:  # noqa: BLE001  (a run that can't be opened: its panels say)
            return [], [], 0

    def at(self, frame):
        """A copy of the document, moved to the slider's time `frame` (None: as it is)."""
        offsets, _, zero = self.frames()
        if frame is None or frame == zero:
            return fg.plain_copy(self.doc)
        if not 0 <= frame < len(offsets):
            raise ValueError("The figure has no such time.")
        return fg.shift_times(self.doc, offsets[frame])

    def state(self):
        with self.lock:
            if self.doc is None:
                return dict(rev=self.rev, panels=[], kinds=KIND_LIST, earlier=self._earlier())
            doc, names = self.doc, nodes.letters(self.doc)
            fields = self.fields(doc)
            rows, cols = de.grid_shape(doc)
            grid = doc.get("grid") or {}
            _, labels, zero = self.frames()
            return dict(
                rev=self.rev, note=self.note, undo=bool(self.past), redo=bool(self.future),
                kinds=KIND_LIST, styles=list(fg.list_styles()),
                tracks=self.tracks(doc), aside=len(doc.get(de.OFF_GRID) or []), suptitle=doc.get("suptitle") or "",
                grid=dict(widths=grid.get("widths") or [1] * cols,
                          heights=grid.get("heights") or [1] * rows),
                times=dict(labels=list(labels), at=zero) if len(labels) else None,
                panels=[dict(id=p["id"], letter=names[p["id"]], kind=KINDS[p["kind"]].name, type=p["kind"],
                             title=p.get("title") or "", cell=list(_cell(p)),
                             insets=[int(i["id"]) for i in p.get("insets") or []], sent=p.get("sent") or "",
                             layers=[nodes.layer_name(lay, fields)
                                     for _, lay in figdraw.panel_layers(doc, p)
                                     if lay.get("on", True) is not False])
                        for p in nodes.in_order(doc)])

    def file(self):
        """The document as a file, which 2.x opens too."""
        with self.lock:
            if self.doc is None:
                raise Stale("No figure is open.")
            return json.dumps(self._whole(), indent=1)

    def _whole(self):
        """The document with what another session needs to open it."""
        doc = dict(self.doc, field_names=FIELD_NAMES)
        made = userfields.record(doc)
        return dict(doc, user_fields=made) if made else doc

    def saved(self):
        """What can be opened: figures left open, templates, and saved figures, this run's first."""
        return self._earlier() + [dict(group="Templates, on this run", name=name, path=path)
                                  for name, path in fg.list_templates().items()] + [dict(group=group, name=name, path=path) for group, name, path, _ in saved_list(
            config.figures_dir(self.data.run.path), config.expand(config.get("figures_dir")))]

    def with_data(self, rev, cancelled, fn):
        """fn(document, its arrays) on the drawing thread, as the figure is saved."""
        with self.lock:
            self._need(rev)
            doc, data = fg.plain_copy(self.doc), self.data

        def go():
            with reporting(cancelled=cancelled):
                arrays = data.panel_data(doc, None, cancelled)
                if arrays is None or cancelled():
                    raise Cancelled
                return fn(doc, arrays)
        return self.drawer.submit(carry(go)).result()

    def preview(self, rev, frame, draft, cancelled):
        """The picture, after a length-prefixed JSON of where everything in it is (as pack())."""
        with self.lock:
            self._need(rev)
            doc, data = self.at(frame), self.data

        def draw():
            t0 = time.perf_counter()
            with reporting(cancelled=cancelled):
                # shortcut: series are computed before the picture, not filled in behind it; use
                # FigureData's series_pool when a figure of long series is slow to appear.
                arrays = data.panel_data(doc, None, cancelled)
                if arrays is None:
                    raise Cancelled
                t1 = time.perf_counter()
                pic = picture(doc, arrays, draft, cancelled)
            if pic is None:
                raise Cancelled
            return arrays, pic, dict(read=t1 - t0, draw=time.perf_counter() - t1)

        arrays, pic, secs = self.drawer.submit(carry(draw)).result()
        kinds = {p["id"]: p["kind"] for p in doc["panels"]}
        place = {**pic.place, **{i: fraction_entry(b) for i, b in pic.boxes.items()
                                 if kinds.get(i) in FRACTION_KINDS}}
        ends = limits(self, doc, pic.ends, pic.place)
        with self.lock:
            if rev == self.rev:
                self.drawn = (rev, frame, place)
                self.limits = {(e["panel"], e["axis"], e["end"]): (e["values"], e["alike"]) for e in ends}
                self.origins = {i: tuple(map(float, d["origin"][:2])) for i, d in arrays.items()
                                if kinds.get(i) == "plan" and "origin" in d}
                self.shown = {i: [b[4][0] + x, b[4][1] + x, b[5][0] + y, b[5][1] + y]
                              for i, (x, y) in self.origins.items() for b in [place.get(i)] if b}
        names = nodes.letters(doc)
        missing = [f"panel {names[i]}: {d['missing']}" if i in names else f"an inset: {d['missing']}"
                   for i, d in arrays.items() if d.get("missing")]
        spots = guides(doc, pic.boxes)
        undrawn = [[p["id"], spots[_cell(p)[:2]]] for p in doc["panels"] if p["id"] not in pic.boxes]
        head = dict(
            rev=rev, frame=frame, size=pic.size, inches=[v / pic.dpi for v in pic.size], secs=secs,
            missing=missing, code_error=getattr(pic.fig, "_cv_code_error", None) or "",
            boxes=[[i, b] for i, b in pic.boxes.items()] + undrawn,  # (insets first: a click is on them)
            undrawn=[i for i, _ in undrawn],
            parts=[dict(box=q.box, panel=q.panel, part=q.part, panels=q.panels) for q in pic.parts],
            cells=[[*cell, b] for cell, b in spots.items()],
            limits=ends, marks=_marks(doc, place, arrays))
        text = json.dumps(head, default=float).encode()
        return struct.pack("<I", len(text)) + text + pic.png


def _marks(doc, place, arrays):
    """Where each annotation shown can be grabbed: its grips (click.grips) as fractions of the
    picture.  held: it was drawn at another time than its panel's."""
    anns = doc.get("annotations") or []
    now = {pid: arrays.get(pid, {}).get("time_s") for pid in place}
    return [dict(index=n, panel=pid, kind=a["kind"], name=at_places.ann_name(a), show=a.get("show") or "all",
                 time=None if a.get("time_s") is None else f"{a['time_s'] / 60:g} min", smooth=a.get("smooth", True),
                 held=a.get("show") == "hold" and a.get("time_s") is not None and now[pid] is not None
                 and abs(now[pid] - a["time_s"]) > 1,
                 grips={g: [b[0] + u * (b[1] - b[0]), b[3] - w * (b[3] - b[2])]
                        for g, (u, w) in grips(a, b, (0.5, 0.5)).items()})
            for n, a in enumerate(anns)
            for pid, b in place.items() if ann_on(a, pid) and ann_now(a, pid, now[pid], anns)]
