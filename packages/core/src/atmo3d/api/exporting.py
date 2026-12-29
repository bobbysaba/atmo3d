"""What leaves the Figures Studio: images, animations, tables, templates, the figure on other runs,
and the check before any of them.  The saving is the code `atmo3d render` uses (spec/bundle,
batch, tablefile, checks).

One job at a time, on a thread of its own, taking its turns on the Studio's drawing thread: a
preview waits for one step of it (a frame, a run), not for all.  A job that would replace files
stops before it writes any and names them; the page asks, and sends them back in `replace`."""
import io
import os
import threading
import traceback
from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat

from .. import config, registry
from ..core.run import Cancelled, reporting
from ..figures import batch, checks, draw as figdraw, schema as S, spec as fg, tablefile
from ..figures.render import FigureData
from ..figures.schema.where import Where
from ..figures.edit import clicked, docedit as de, nodes, places as at_places
from ..figures.spec import research
from .inspector import shown_rows

MEDIA = dict(png="image/png", pdf="application/pdf", svg="image/svg+xml", eps="application/postscript",
             tiff="image/tiff")
MOST_RUNS = 200  # (other runs offered, and saved for at once)


class Save(BaseModel):
    """What to save, and how."""
    rev: int
    what: Literal["image", "animation", "tables", "template", "runs"]
    path: str = Field("", max_length=4000)  # (without an extension; runs: a pattern, or none)
    name: str = Field("", max_length=200)  # (a template's, or the figure's on other runs)
    replace: list[str] = Field([], max_length=2000)  # the files the user said to replace
    more: bool = False  # the script and data too
    caption: str | None = Field(None, max_length=20_000)
    fmt: Literal["gif", "mp4"] = "gif"
    step: int = Field(1, ge=1, le=1000)
    end: FiniteFloat | None = None  # the first panel's time in the last frame (s)
    fps: Annotated[FiniteFloat, Field(ge=0.2, le=50)] = 4.0
    dpi: int = Field(110, ge=30, le=600)
    loop: bool = True
    frames: bool = False
    csv: bool = True
    tex: bool = True
    runs: list[str] = Field([], max_length=MOST_RUNS)
    time: FiniteFloat | None = None  # the first panel's on other runs (s)


class Exists(Exception):
    """Files that would be replaced."""


def base_of(path):
    """Where to save, as an absolute path without an image's extension."""
    path = os.path.expanduser(os.path.expandvars(path.strip()))
    if not os.path.isabs(path) or not os.path.basename(path):
        raise ValueError("Type a whole path to save to: a folder and a name, such as ~/figures/storm.")
    stem, ext = os.path.splitext(os.path.abspath(path))
    return stem if ext.lower().lstrip(".") in (*batch.IMAGE_FORMATS, "gif", "mp4") else os.path.abspath(path)


class Exporter:
    def __init__(self, studio):
        self.studio = studio
        self.job = None  # (what the page shows of the last one)
        self._stop = threading.Event()

    # -------------------------------------------------------- one job
    def start(self, ask):
        s = self.studio
        with s.lock:
            s._need(ask.rev)
            if self.job and self.job["running"]:
                raise ValueError("Something else is being saved: wait for it, or stop it.")
            doc, data = fg.plain_copy(s.doc), s.data
            base = base_of(ask.path) if ask.what in ("image", "animation", "tables") else ""
            if ask.what == "image":
                s.save_as = base
                if len(doc["runs"]) > 1:
                    config.set_state("last_multi_run_dir", os.path.dirname(base))
            stop = self._stop = threading.Event()
            job = self.job = dict(what=ask.what, running=True, text="Starting…", files=[], notes=[], exists=[], error="")
        threading.Thread(target=self._run, args=(getattr(self, "_" + ask.what), job, stop, ask, doc, data, base),
                         daemon=True, name="atmo3d-export").start()
        return dict(job)

    def stop(self):
        self._stop.set()
        return self.job and dict(self.job)

    def _run(self, save, job, stop, ask, doc, data, base):
        def say(text):  # (between two steps: also where a job stops)
            if stop.is_set():
                raise Cancelled
            job["text"] = text[:1].upper() + text[1:]

        def turn(fn):
            def go():
                with reporting(lambda done, total, what: job.update(text=f"Reading {what}"), stop.is_set):
                    return fn()
            say(job["text"])
            return self.studio.drawer.submit(go).result()

        def free(paths):
            there = [p for p in paths if os.path.exists(p) and p not in ask.replace]
            if there:
                job["exists"] = there
                raise Exists

        try:
            save(ask, doc, data, base, job, say, turn, free)
            job["text"] = "Saved" if job["files"] else "Nothing was saved"
        except Exists:
            job["text"] = ""
        except (Cancelled, InterruptedError):
            job["text"] = "Stopped"
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            job.update(text="", error=str(e) or type(e).__name__)
        finally:
            job["running"] = False

    @staticmethod
    def _missing(doc, arrays):
        names = nodes.letters(doc)
        return [f"{f'panel {names[i]}' if i in names else 'an inset'} is empty: {d['missing']}"
                for i, d in arrays.items() if d.get("missing")]

    def _image(self, ask, doc, data, base, job, say, turn, free):
        paths = fg.bundle_paths(doc, base)
        free(paths.values() if ask.more else [paths["image"], paths["spec"]])
        if ask.more and ask.caption is not None:
            doc["caption"] = ask.caption
        say("reading the data")
        arrays = turn(lambda: data.panel_data(doc))
        say("drawing")
        if ask.more:
            job["files"] = list(turn(lambda: fg.save_bundle(doc, arrays, base)).values())
        else:
            job["files"] = [turn(lambda: fg.save_image(doc, arrays, paths["image"], thumb=fg.thumb_path(paths["spec"]))),
                            fg.save_spec(doc, base)]
        job["notes"] = self._missing(doc, arrays)

    def _animation(self, ask, doc, data, base, job, say, turn, free):
        if not fg.animated(doc):
            raise ValueError("Time series and time–height panels show every time already: there is nothing to step.")
        spec = fg.bundle_paths(doc, base)["spec"]
        free([f"{base}.{ask.fmt}", spec] + [f"{base}_frames"] * ask.frames)
        offsets = turn(lambda: batch.frame_offsets(data, doc, ask.step, ask.end))
        if len(offsets) < 2:
            raise ValueError("No later output times with data in every panel: move the panels' times earlier, "
                             "or take fewer outputs per step.")
        if len(offsets) > batch.MAX_FRAMES:
            raise ValueError(f"More than {batch.MAX_FRAMES} frames: take a larger step or an earlier end.")
        path, n, missing = batch.save_gif(data, doc, base, offsets, ask.fps, ask.dpi, ask.loop, ask.frames, say, ask.fmt, turn)
        job["files"] = [path, fg.save_spec(doc, base)] + [f"{base}_frames"] * ask.frames
        job["notes"] = [f"{n} frames, {os.path.getsize(path) / 1e6:.1f} MB"] + \
            [f"{missing} of them with an empty panel"] * bool(missing)

    def _tables(self, ask, doc, data, base, job, say, turn, free):
        if not (ask.csv or ask.tex):
            raise ValueError("Choose CSV or LaTeX.")
        arrays = turn(lambda: data.panel_data(doc))
        paths = tablefile.table_paths(doc, arrays, base, ask.csv, ask.tex)
        if not paths:
            raise ValueError("No table panel with values to save.")
        free(paths)
        job["files"] = tablefile.save_tables(doc, arrays, base, ask.csv, ask.tex)

    def _template(self, ask, doc, data, base, job, say, turn, free):
        free([os.path.join(fg.templates_dir(), batch.file_name(ask.name) + ".json")])
        job["files"] = [fg.save_template(doc, ask.name)]

    def _runs(self, ask, doc, data, base, job, say, turn, free):
        runs, bad = batch.run_paths(ask.runs, "")
        if bad:
            raise ValueError("No such run folder: " + ", ".join(bad))
        if not runs:
            raise ValueError("Pick at least one run.")
        name, fmt = batch.file_name(ask.name) or "figure", (doc.get("export") or {}).get("format", "png")
        if ask.path.strip():
            base_of(ask.path)
        try:
            plan = batch.plan(runs, name, ask.path, fmt)
        except (KeyError, IndexError) as e:
            raise ValueError("The path can hold {run}, {parent} and {name}.") from e
        free([p for _, to in plan for p in batch.run_outputs(doc, to, fmt, ask.more)])
        # (the figure's own code goes along only as it is here: ticked by the user, or off)
        fd, code = FigureData(data.run, data.F, self.studio.registry()), bool((doc.get("code") or {}).get("on"))
        for k, (rp, to) in enumerate(plan):
            say(f"run {k + 1} of {len(plan)}: {batch.run_label(rp)}")
            try:
                files, notes = turn(lambda: batch.save_on_run(fd, doc, name, rp, to, fmt, ask.more, ask.time, code,
                                                              self._stop.is_set))
            except (Cancelled, InterruptedError):
                raise
            except Exception as e:  # noqa: BLE001  (the other runs still get theirs)
                traceback.print_exc()
                job["notes"].append(f"{batch.run_label(rp)} failed: {e}")
                continue
            job["files"].append(files[0])
            job["notes"] += [f"{batch.run_label(rp)}: {note}" for note in notes]

    # -------------------------------------------------------- what the page asks first
    def options(self, rev):
        """What the Export dialog starts with."""
        s = self.studio
        with s.lock:
            s._need(rev)
            doc, run = s.doc, s.data.run
            several = len(doc["runs"]) > 1
            folder = config.state("last_multi_run_dir") if several else config.figures_dir(run.path)
            times = []
            try:
                refs = fg.time_refs(doc) if fg.animated(doc) else []
                if refs:
                    first = s.data.open_run(refs[0][0])[0]
                    ks = [fg.tindex(first, refs[0][1] + dt) for dt in batch.frame_offsets(s.data, doc, limit=None)]
                    times = [[first.time_label(k), float(first.times[k])] for k in ks]
            except Exception:  # noqa: BLE001  (a run that can't be opened: nothing to step)
                pass
            return dict(
                sections=shown_rows(s, [r for r in at_places.rows_at(doc, Where()) if r.section == "Export"]),
                path=s.save_as or (os.path.join(folder, "figure") if folder else ""),
                caption=doc.get("caption") or research.caption(doc), times=times, most=batch.MAX_FRAMES,
                video="" if fg.video_encoder() else fg.VIDEO_HELP.replace("<code>", "").replace("</code>", ""),
                tables=any(p["kind"] == "table" for p in doc["panels"]), templates=fg.templates_dir())

    def runs(self):
        """[[label, path]] of the runs to draw the figure on: under the runs root, beside the open
        one, and recent."""
        own = self.studio.data.run.path
        found = [*config.scan_runs()[0], *registry.sibling_runs(own), *registry.recent_runs()]
        return [[batch.run_label(p), p] for p in dict.fromkeys(map(os.path.abspath, found)) if p != own][:MOST_RUNS]

    def image(self, rev, cancelled):
        """(the image as it would be saved, its media type, a file name), for the browser."""
        def draw(doc, arrays):
            buf, fmt = io.BytesIO(), doc["export"]["format"]
            figdraw.save(doc, figdraw.draw(doc, arrays), buf, format=fmt, **fg.save_kw(doc))
            return buf.getvalue(), MEDIA.get(fmt, "application/octet-stream"), \
                f"{os.path.basename(self.studio.save_as) or 'figure'}.{fmt}"
        return self.studio.with_data(rev, cancelled, draw)

    def check(self, rev, minimum, cancelled):
        """What to look at before saving (figures/checks), each with the setting to go to."""
        def look(doc, arrays):
            names, out = nodes.letters(doc), []
            for f in checks.check(doc, arrays, minimum):
                row = S.row_for(f.setting, "fill" if f.layer is not None else None)
                if f.layer is not None:
                    where = Where("panel", de.panel_by_id(doc, f.panel)["kind"], f.panel, layer=f.layer)
                else:
                    where = clicked.nearest(doc, row, f.panel) if row else None
                to = None if where is None else at_places.node_of(doc, where, at_places.part_of(row))
                out.append(dict(
                    text=" and ".join([f"Panel {names[i]}" for i in (f.panel, f.other) if i in names] or ["Figure"]) +
                    f": {f.message}", label=row.label if to else "Open panel",
                    node=to[0] if to else "figure" if f.panel is None else f"panel:{f.panel}",
                    fold=to[1] if to else None, tool=at_places.tool_of(row) or "" if to else "", row=row.id if to else ""))
            return out
        return self.studio.with_data(rev, cancelled, look)
