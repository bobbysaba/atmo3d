"""Linked inspection, owned by one CM1 viewer and its parcel file."""
from html import escape

import numpy as np
import panel as pn
from bokeh.events import Tap
from bokeh.models import ColumnDataSource, HoverTool, LinearAxis, Range1d, Span
from bokeh.plotting import figure

from atmo3d.theme import GRID, MUTED
from atmo3d.viewer.fieldmenu import FieldSelect
from atmo3d.viewer.ui import _bokeh, _html, style_fig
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
        self._build_card()
        self.picks = {}
        self.scene = []
        self.pending = set()
        self.failed = set()
        self.serial = 0

    def _build_card(self):
        """Floating card in the 3D view, like the streamline one: a variable and the
        height along the inspected parcel and the pinned ones, over the parcel times."""
        names = [n for n in self.pf.vars if n != "mtime"]
        self.var = FieldSelect(groups=P.var_choices(self.pf), width=220, height=32,
                               margin=(4, 4), value=next((n for n in ("w", "z") if n in names),
                                                         names[0] if names else None))
        self.var.param.watch(lambda ev: self.refresh(), "value")
        self.card_pin = pn.widgets.Button(name="", icon="pin", button_type="light",
                                          button_style="outline", width=34, height=32,
                                          margin=(4, 4), visible=False,
                                          description="Pin this parcel to compare it with "
                                                      "others")
        self.card_pin.on_click(self.pin)
        self.card_big = pn.widgets.Toggle(name="", icon="arrows-maximize", button_type="light",
                                          button_style="outline", width=34, height=32,
                                          margin=(4, 4))
        close = pn.widgets.Button(name="", icon="x", button_type="light",
                                  button_style="outline", width=34, height=32, margin=(4, 4),
                                  description="Clear the inspected parcel and the pins")
        close.on_click(lambda ev: self.clear())
        self.card_info = _html(sizing_mode="stretch_width")
        # fixed ranges fitted to the values (an automatic one would take in the heights)
        fig = figure(sizing_mode="stretch_width", height=210, tools="pan,wheel_zoom,"
                     "box_zoom,reset,save", x_axis_label="time (min)", y_axis_label="",
                     x_range=Range1d(0, 1), y_range=Range1d(0, 1), active_scroll="wheel_zoom")
        style_fig(fig)
        fig.min_border_right = 10
        fig.extra_y_ranges = {"z": Range1d(0, 1)}
        fig.add_layout(LinearAxis(y_range_name="z", axis_label="height (km)",
                                  axis_line_color=GRID, major_tick_line_color=GRID,
                                  minor_tick_line_color=None, major_label_text_color=MUTED,
                                  axis_label_text_color=MUTED,
                                  axis_label_text_font_style="normal"), "right")
        self.card_src = ColumnDataSource(dict(xs=[], ys=[], zs=[], color=[], name=[]))
        fig.multi_line("xs", "zs", source=self.card_src, y_range_name="z",
                       line_color="color", line_alpha=0.6, line_width=1, line_dash="dashed")
        r = fig.multi_line("xs", "ys", source=self.card_src, line_color="color", line_width=2)
        fig.add_tools(HoverTool(renderers=[r], tooltips=[("", "@name"),
                                                         ("t", "$x{0.0} min"),
                                                         ("value", "$y{0.000}")]))
        self.card_now = Span(dimension="height", line_color=MUTED, line_dash="dotted",
                             line_width=1.5, location=None)
        fig.add_layout(self.card_now)
        fig.on_event(Tap, lambda ev: self.seek(ev.x))
        self.card_fig = fig
        self.card = pn.Column(
            pn.Row(self.card_info, self.var, self.card_pin, self.card_big, close, margin=0,
                   sizing_mode="stretch_width"),
            _bokeh(fig, sizing_mode="stretch_width"),
            visible=False, margin=0,
            styles={"position": "absolute", "right": "12px", "bottom": "12px",
                    "width": "min(600px, 46vw)", "z-index": "25", "padding": "6px 8px",
                    "background": "rgba(17,23,35,0.94)", "border": f"1px solid {GRID}",
                    "border-radius": "10px", "box-shadow": "0 6px 20px rgba(0,0,0,.45)"})
        self.card_big.param.watch(lambda ev: self.place_card(), "value")

    def place_card(self, *_):
        """Show the card in the 3D view while a parcel is inspected or pinned, above the
        streamline card when that one is open too."""
        v, big = self.v, self.card_big.value
        self.card_fig.height = 440 if big else 210
        self.card_big.icon = "arrows-minimize" if big else "arrows-maximize"
        below = getattr(v, "sl_card", None)
        bottom = 12
        if below is not None and below.visible:
            bottom += (520 if v.sl_big.value else 290)
        self.card.styles = dict(self.card.styles, bottom=f"{bottom}px",
                                width="min(1200px, 92vw)" if big else "min(600px, 46vw)")
        self.card.visible = (v.workspace.value == "3D"
                             and bool(self.current or self.pins))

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
        self.var.groups = P.var_choices(self.pf)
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
        if self.v.par_plot_kind.value == "time":
            self.seek(ev.x)

    def seek(self, minutes):
        """Move the inspection time to `minutes` (a tap on a plot over time)."""
        if minutes is None or not np.isfinite(minutes) or not (self.current or self.pins):
            return
        self.time = float(np.clip(minutes * 60, self.pf.times[0], self.pf.times[-1]))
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
        names = tuple(n for n in dict.fromkeys((*pf.vars, self.var.value))
                      if n and n != "mtime" and n not in tr and pf.has(n))
        ps = P.ParcelSet([pid])
        if pf.ready(ps, names):
            tr.update(pf.trajectories(ps, names))
            return ""
        key = (pid, names)
        if key in self.failed:
            return "Additional variables unavailable"
        if key not in self.pending:
            self.pending.add(key)

            def done(failed):
                if v.pf is not pf:
                    return
                self.pending.discard(key)
                if failed:
                    self.failed.add(key)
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
        pinned = self.current in self.pins
        self.card_pin.param.update(
            visible=bool(self.current), icon="pinned-off" if pinned else "pin",
            description="Unpin this parcel" if pinned else
            "Pin this parcel to compare it with others")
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
        card, card_rows = [], []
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
                card_rows.append(label + " · hidden")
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
            var, z = self.var.value, tr["z"][:, 0]
            span = (f"z {np.nanmin(z):.2f}–{np.nanmax(z):.2f} km" if np.isfinite(z).any()
                    else "no positions")
            if var in tr:
                card.append((f"{name} #{pid}", color, tr[var][:, 0], z))
            card_rows.append(f"{label} · {span}" + (f" · {status}" if status else ""))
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
        self.draw_card(card, card_rows, t)

    def draw_card(self, lines, rows, t):
        """The card's plot: the chosen variable (solid) and the height (dashed) of each
        parcel over the parcel times, the inspection time dotted."""
        tm = self.pf.times / 60
        self.card_src.data = dict(xs=[tm] * len(lines), ys=[L[2] for L in lines],
                                  zs=[L[3] for L in lines], color=[L[1] for L in lines],
                                  name=[L[0] for L in lines])
        self.card_now.location = t / 60 if rows else None
        self.card_fig.yaxis[0].axis_label = self.pf.title(self.var.value) \
            if self.var.value else ""

        def fit(rng, arrays, pad=0.05):
            a = np.concatenate([np.asarray(x, np.float64).ravel() for x in arrays]) \
                if arrays else np.empty(0)
            a = a[np.isfinite(a)]
            lo, hi = (float(a.min()), float(a.max())) if a.size else (0.0, 1.0)
            d = pad * (hi - lo) if hi > lo else (abs(lo) * 0.1 or 1.0)
            rng.update(start=lo - d, end=hi + d, reset_start=lo - d, reset_end=hi + d)
        fit(self.card_fig.x_range, [tm], pad=0)
        fit(self.card_fig.y_range, [L[2] for L in lines])
        fit(self.card_fig.extra_y_ranges["z"], [L[3] for L in lines])
        head = (f"<b>{len(rows)} parcels</b>" if len(rows) > 1 else "<b>Parcel</b>") + \
            f" · {t / 60:g} min"
        self.card_info.object = (
            f'<div class="cv-status" style="line-height:1.35">{head}'
            f'<div style="max-height:4.2em;overflow-y:auto">'
            + "".join(f"<div>{r}</div>" for r in rows) + "</div></div>")
        self.place_card()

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
