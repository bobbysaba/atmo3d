"""Linked inspection, owned by one CM1 viewer and its parcel file."""
from html import escape

import numpy as np
import panel as pn
from bokeh.events import Tap
from bokeh.models import ColumnDataSource, Span

from atmo3d.viewer.ui import _html
from . import parcel_scene as scene
from . import parcels as P

COLORS = ("#ffdc52", "#35e4ff", "#ff75c3", "#aaff70", "#ff985c")


def overlay(fig):
    lines = ColumnDataSource(dict(xs=[], ys=[], color=[]))
    points = ColumnDataSource(dict(x=[], y=[], color=[]))
    fig.multi_line("xs", "ys", source=lines, line_color="color", line_width=3)
    fig.scatter("x", "y", source=points, size=13, fill_color="color",
                line_color="#161926", line_width=2)
    return lines, points


def spatial(tr, idx, per, section=None):
    """Full-resolution paths with breaks at missing positions, wraps and section exits."""
    x, y, z = (tr[k][idx] for k in "xyz")
    valid = np.isfinite(x + y + z)
    links = P.joined(x, y, per)
    if section:
        x, near = project(x, y, *section)
        valid &= near
        y = z
    data = P.polylines(dict(x=np.where(valid, x, np.nan), y=np.where(valid, y, np.nan)),
                       breaks=~links)
    return data["x"], data["y"]


def project(x, y, a, b, width):
    s, d = P.section_xy(x, y, a, b)
    return s, (abs(d) <= width) & (s >= 0) & (s <= np.hypot(b[0] - a[0], b[1] - a[1]))


class Inspector:
    def __init__(self, viewer):
        self.v = viewer
        self.run, self.pf = viewer.run, viewer.pf
        self.current = self.time = None
        self.pins = []
        self.map_pick = pn.widgets.Checkbox(name="Map click inspects nearest active head")
        self.info = _html("")
        self.buttons = []
        self.map = overlay(viewer.fig)
        self.section = overlay(viewer.xs_fig)
        self.history = overlay(viewer.pp_fig)
        self.cursor = Span(dimension="height", line_color=COLORS[0], line_dash="dashed",
                           line_width=2, visible=False)
        viewer.pp_fig.add_layout(self.cursor)
        viewer.pp_fig.on_event(Tap, self.tap)
        self.picks = {}
        self.scene = []
        self.pending = set()
        self.failed = set()
        self.serial = 0

    def bind_run(self):
        # The viewer refreshes saved sets on an in-place run swap.
        if self.run is self.v.run and self.pf is self.v.pf:
            return
        self.run, self.pf = self.v.run, self.v.pf
        self.v.playback.reset(redraw=False)
        self.v.playback.bounds()
        self.drop()
        self.scene.clear()
        self.picks.clear()
        self.pending.clear()
        self.failed.clear()
        self.map_pick.value = False
        self.draw([], 0.)

    def controls(self, map_mode=False):
        info = self.info.clone()
        self.info.link(info, object="object")
        pid = pn.widgets.IntInput(name="Parcel ID in active set", start=0, value=0, width=150)
        choose = pn.widgets.Button(name="Inspect")
        choose.on_click(lambda ev: self.choose(pid.value))
        pin = pn.widgets.Button(name="Pin", disabled=True)
        pin.on_click(self.pin)
        clear = pn.widgets.Button(name="Clear inspection")
        clear.on_click(lambda ev: self.clear())
        self.buttons.append(pin)
        return pn.Column(
            _html("Click a 3D path or head, or enter a parcel ID. Pin a parcel and "
                  "inspect another to compare. Tap the Over time plot to move the marker."),
            *([self.map_pick] if map_mode else []),
            pn.FlexBox(pid, choose, pin, clear, align_items="flex-end"), info,
            sizing_mode="stretch_width")

    def state(self):
        return dict(run=str(self.run.path), signature=self.pf.sig,
                    current=list(self.current) if self.current else None,
                    pins=[list(p) for p in self.pins], time=self.time)

    def valid(self, ref):
        return (isinstance(ref, (tuple, list)) and len(ref) == 2
                and isinstance(ref[0], str) and isinstance(ref[1], int)
                and any(e["id"] == ref[0] and ref[1] in e["set"].ids
                        for e in self.v.psets.values()))

    def restore(self, state, errors):
        if (not isinstance(state, dict) or state.get("run") != str(self.run.path)
                or state.get("signature") != self.pf.sig):
            return
        pins = state.get("pins")
        for ref in pins if isinstance(pins, list) else []:
            if self.valid(ref) and tuple(ref) not in self.pins:
                self.pins.append(tuple(ref))
            else:
                errors.append("Skipped invalid parcel pin")
        ref = state.get("current")
        if self.valid(ref):
            self.current = tuple(ref)
        elif ref is not None:
            errors.append("Skipped invalid inspected parcel")
        t = state.get("time")
        if isinstance(t, (int, float)) and np.isfinite(t):
            self.time = float(t)

    def drop(self, layer=None):
        self.pins = [p for p in self.pins if layer and p[0] != layer]
        if self.current and (not layer or self.current[0] == layer):
            self.current = None
        if not self.current and not self.pins:
            self.time = None

    def clear(self):
        self.drop()
        self.refresh(scene=self.v.playback.follow.value == "Inspected parcel")

    def pin(self, event):
        if self.current in self.pins:
            self.pins.remove(self.current)
        elif self.current:
            self.pins.append(self.current)
        self.refresh()

    def choose(self, pid, layer=None, time=None):
        v = self.v
        layer = layer or v.psets.get(v.par_list.value, {}).get("id")
        ref = (layer, pid)
        if not self.valid(ref):
            self.info.object = "Parcel ID unavailable in this set."
            return
        self.current, self.time = ref, time
        if self.v.playback.time is not None and time is not None:
            self.v.playback.pause()
            self.v.playback.seek(time)
        elif self.v.playback.follow.value == "Inspected parcel":
            self.v._par_redraw()
        else:
            self.refresh()

    def nearest(self, x, y):
        data = self.v.par_head_src.data
        i = np.flatnonzero(np.asarray(data["set"]) == self.v.par_list.value)
        if not len(i):
            self.info.object = "Show heads in the active set first."
            return
        k = i[np.argmin(np.hypot(data["x"][i] - x, data["y"][i] - y))]
        self.choose(int(data["pid"][k]))

    def tap(self, ev):
        if (ev.x is not None and np.isfinite(ev.x) and (self.current or self.pins)
                and self.v.par_plot_kind.value == "time"):
            self.time = float(np.clip(ev.x * 60, self.pf.times[0], self.pf.times[-1]))
            if self.v.playback.time is not None:
                self.v.playback.pause()
                self.v.playback.seek(self.time)
            else:
                self.refresh()

    def attach(self):
        self.scene = []
        self.picks.clear()

    def register(self, trace, data):
        """Keep the source columns server-side. Reject delayed hits after slot reuse."""
        self.serial += 1
        token = self.serial
        self.picks[trace.meta] = (token, data.pop("pid"), data.pop("sample", None))
        data["customdata"] = np.full(len(data["x"]), token, dtype=np.int32)

    def click(self, event):
        v = self.v
        points = (event.new or {}).get("points") or []
        if (not points or v.par_volume.pick.value or v._s3 is None or v._fig3d is None
                or v.pf is not self.pf or not v.par_3d.value):
            return
        p = points[0]
        c, k = p.get("curveNumber"), p.get("pointNumber")
        if not isinstance(c, int) or not 0 <= c < len(v._fig3d.data):
            return
        tr = v._fig3d.data[c]
        if not isinstance(tr.meta, str) or tr.meta not in self.picks:
            return
        token, ids, samples = self.picks[tr.meta]
        if (p.get("customdata", token) != token or not isinstance(k, int)
                or not 0 <= k < len(ids) or not np.isfinite(ids[k])):
            return
        for axis in "xyz":
            value = getattr(tr, axis)[k]
            if not np.isfinite(value) or not np.isclose(p.get(axis, value), value, atol=1e-3):
                return
        t = (v.playback.scene_time(v.run.times[v._s3["t"]]) if samples is None
             else self.pf.times[int(samples[k])])
        v.plot3d.click_data = None
        self.choose(int(ids[k]), tr.legendgroup, float(t))

    def extras(self, pid, tr):
        """Read remaining output variables for one ID, never the whole displayed set."""
        pf, v = self.pf, self.v
        names = tuple(n for n in pf.vars if n != "mtime" and n not in tr)
        ps = P.ParcelSet([pid])
        if pf.ready(ps, names):
            tr.update(pf.trajectories(ps, names))
            return ""
        if pid in self.failed:
            return "Additional variables unavailable"
        if pid not in self.pending:
            self.pending.add(pid)

            def done(failed):
                if v.pf is not pf:
                    return
                self.pending.discard(pid)
                if failed:
                    self.failed.add(pid)
                if v.pf is pf and any(r and r[1] == pid for r in [self.current, *self.pins]):
                    self.refresh()

            def job():
                try:
                    pf.trajectories(ps, names)
                except Exception:
                    v._schedule(lambda: done(True))
                else:
                    v._schedule(lambda: done(False))
            v.pools["par"].submit(job)
        return "Loading variables…"

    def refresh(self, scene=False):
        """Update linked overlays and optionally the visible 3D population."""
        v = self.v
        names = v._par_names()
        layers = {ref[0] for ref in [self.current, *self.pins] if ref}
        trajs = []
        for name, entry in v.psets.items():
            if (scene or entry["id"] in layers) and v._par_shown(entry):
                if not self.pf.ready(entry["set"], names):
                    v._par_redraw()  # rejoin the normal background loading path
                    return
                trajs.append((name, entry, self.pf.trajectories(entry["set"], names)))
        if scene:
            v._par_3d(trajs)
        self.draw(trajs, float(v.run.times[v.t]))

    def draw(self, trajs, ts):
        v, pf = self.v, self.pf
        refs = list(dict.fromkeys(([self.current] if self.current else []) + self.pins))
        for button in self.buttons:
            button.disabled = not self.current
            button.name = "Unpin" if self.current in self.pins else "Pin"
        t = ts if self.time is None else self.time
        if v.playback.time is not None:
            t = v.playback.time
        history = v.par_plot_kind.value == "time"
        self.cursor.visible = bool(refs and history)
        self.cursor.location = t / 60
        rows = [f"<b>Inspection · {t / 60:g} min</b>"] if refs else []
        visible = {e["id"]: tr for _, e, tr in trajs}
        entries = {e["id"]: (name, e) for name, e in v.psets.items()}
        per = P.period(v.run)
        drawings = {key: [] for key in ("map", "section", "history")}
        count = 0
        for i, ref in enumerate(refs):
            layer, pid = ref
            name, e = entries[layer]
            color = COLORS[i % len(COLORS)]
            label = f'<b style="color:{color}">{escape(name)} #{pid}</b>'
            if ref in self.pins:
                label += " · pinned"
            if layer not in visible:
                rows.append(label + " · hidden")
                continue
            col = np.searchsorted(e["set"].ids, pid)
            tr = {k: a[:, col:col + 1] for k, a in visible[layer].items()}
            status = self.extras(pid, tr)
            interp = v.par_interp.value
            values = dict(zip("xyz", (float(a[0]) for a in P.heads(pf, tr, t, interp, per))))
            valid = np.isfinite(list(values.values())).all()
            for k, a in tr.items():
                if k not in values:
                    values[k] = P.at_time(pf, a, t, interp)[0]
            details = [f"{escape(pf.title(k))} {a:.5g}" for k, a in values.items() if np.isfinite(a)]
            if status:
                details.append(status)
            rows.append(label + "<br>" + (" · ".join(details) if valid else "Missing position"))
            y = v.par_plot_y.value
            if history and y:
                point = (t / 60, values[y]) if valid and np.isfinite(values[y]) else None
                drawings["history"].append((pf.times / 60, tr[y][:, 0], color, point))
            for key, stamp in (("map", ts), ("section", v._par_xs_t)):
                section = None
                if key == "section":
                    if stamp is None or len(v.xs_pts) != 2:
                        continue
                    section = (*v.xs_pts, v.par_xs_within.value or 0.)
                moved = v._par_moving(tr, stamp)
                idx = np.arange(pf.nt)[v._par_window(e, stamp)]
                xs, ys = spatial(moved, idx, per, section)
                x, y, z = (a[0] for a in P.heads(pf, moved, t, interp, per))
                point = (x, y) if valid else None
                if section:
                    s, near = project(x, y, *section)
                    point = (s, z) if valid and near else None
                drawings[key].append((xs, ys, color, point))
            if v._s3 is not None and v.par_3d.value and getattr(v, "_par_pairs", None):
                self.draw_scene(count, tr, e, color, t, per)
                count += 1
        for pair in self.scene[count:]:
            for trace in pair:
                if len(trace.x):
                    trace.update(x=[], y=[], z=[])
        for key, paths in drawings.items():
            lines, markers = getattr(self, key)
            if paths or len(lines.data["xs"]):
                lines.data = dict(xs=[p[0] for p in paths], ys=[p[1] for p in paths],
                                  color=[p[2] for p in paths])
                points = [p for p in paths if p[3] is not None]
                markers.data = dict(x=[p[3][0] for p in points], y=[p[3][1] for p in points],
                                    color=[p[2] for p in points])
        self.info.object = "<br>".join(rows)

    def draw_scene(self, i, tr, e, color, t, per):
        import plotly.graph_objects as go
        v, s = self.v, self.v._s3
        if i >= len(self.scene):
            v._fig3d.add_traces([go.Scatter3d(x=[], y=[], z=[], mode=mode,
                                               meta=f"inspection{i}-{mode}",
                                               hoverinfo="skip", showlegend=False)
                                 for mode in ("lines", "markers")])
            self.scene.append(v._fig3d.data[-2:])
        line, marker = self.scene[i]
        stamp = float(v.run.times[s["t"]])
        moved = v._par_moving(tr, stamp)
        scene_time = v.playback.scene_time(stamp)
        if v.playback.time is not None:
            t = scene_time
        idx = np.arange(self.pf.nt)[v._par_window(e, scene_time)]
        bands, count = scene.paths(moved, idx, s["box"], s["ztop"], per, "", False)
        line.update(**(bands[0] if count else dict(x=[], y=[], z=[])),
                    line=dict(color=color, width=7))
        xyz = P.heads(self.pf, moved, t, v.par_interp.value, per)
        ok = scene.inside(*xyz, s["box"], s["ztop"])
        marker.update(**{k: a[ok] for k, a in zip("xyz", xyz)}, marker=dict(color=color, size=6))
