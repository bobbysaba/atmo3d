"""CM1 scene clock and camera tracking. All clock mutations run on the document thread."""
import numpy as np
import panel as pn

from . import parcels as P


def centroid(xyz, per):
    """Mean of complete positions, using circular means on periodic axes."""
    points = np.column_stack(xyz)
    points = points[np.isfinite(points).all(axis=1)]
    if not len(points):
        return None
    target = points.mean(axis=0, dtype=float)
    for i, length in enumerate(per or ()):
        if length:
            phase = np.exp((2j * np.pi / length) * points[:, i].astype(float)).mean()
            if abs(phase) < 1e-7:  # no preferred direction
                return None
            target[i] = np.angle(phase) * length / (2 * np.pi)
    return target


def displacement(target, previous, per):
    delta = target - previous
    for i, length in enumerate(per or ()):
        if length:
            delta[i] = (delta[i] + length / 2) % length - length / 2
    return delta


def translate(fig, live, delta):
    """Move eye and centre together, preserving user pan, orientation and distance."""
    scene = fig.layout.scene
    camera = live or scene.camera.to_plotly_json()
    patch = {}
    for axis, distance in zip("xyz", delta):
        bounds = scene[axis + "axis"].range
        if not bounds or bounds[1] == bounds[0] or scene.aspectratio[axis] is None:
            return live
        shift = distance * scene.aspectratio[axis] / (bounds[1] - bounds[0])
        for key in ("center", "eye"):
            patch[f"scene.camera.{key}.{axis}"] = float(camera.get(key, {}).get(
                axis, 1.25 if key == "eye" else 0.) + shift)
    fig.plotly_relayout(patch)
    return scene.camera.to_plotly_json()


class Playback:
    def __init__(self, viewer):
        self.v = viewer
        self.time = self.timer = self.previous = self.pending = None
        self.busy_status = None
        self.epoch = 0
        self.setting = False
        self.mode = pn.widgets.Select(name="Field playback", options=["Frozen", "Evolving"], width=130)
        self.follow = pn.widgets.Select(name="Camera", options=["Free", "Inspected parcel",
                                                               "Active set centroid"], width=170)
        self.speed = pn.widgets.Select(name="Frames/s", options=[1, 2, 4, 8], value=2, width=90)
        self.slider = pn.widgets.FloatSlider(name="Parcel time (min)", step=1 / 60, format="0.000",
                                             sizing_mode="stretch_width")
        self.status = pn.pane.HTML("")
        self.follow.description = ("Tracking preserves the current framing. Pan to change the "
                                   "offset. Missing positions suspend tracking.")
        self.mode.description = ("Frozen moves parcels over the rendered fields. Evolving "
                                 "snaps to the nearest field output and updates the viewer.")
        self.play = pn.widgets.Button(name="Play", width=65)
        self.play.on_click(self.toggle)
        back = pn.widgets.Button(name="Previous", width=80)
        forward = pn.widgets.Button(name="Next", width=60)
        reset = pn.widgets.Button(name="End playback", width=120)
        back.on_click(lambda e: self.step(-1))
        forward.on_click(lambda e: self.step(1))
        reset.on_click(lambda e: self.reset())
        # Bound the browser queue too. A slow WebGL client must get a chance to
        # paint and deliver Pause before the server advances the clock again.
        self.sent = pn.widgets.TextInput(visible=False)
        self.painted = pn.widgets.TextInput(visible=False)
        self.sent.jscallback(args={"painted": self.painted}, value="""
            const token = cb_obj.value;
            requestAnimationFrame(() => requestAnimationFrame(() => {
                if (cb_obj.value === token) painted.value = token;
            }));
        """)
        self.controls = pn.Column(
            self.sent, self.painted,
            pn.Row(self.mode, self.follow), self.slider,
            pn.Row(back, self.play, forward, self.speed, align="end"),
            pn.Row(reset, self.status), sizing_mode="stretch_width")
        self.slider.param.watch(self.scrub, "value")
        self.speed.param.watch(self.change_speed, "value")
        self.mode.param.watch(self.change_mode, "value")
        self.follow.param.watch(self.change_target, "value")
        viewer.workspace.param.watch(lambda ev: self.pause(), "value")
        viewer.tslider.param.watch(self.viewer_changed, "value")
        self.bounds()

    def wait_for_paint(self):
        if self.v.doc is not None:
            self.sent.value = str(int(self.sent.value or 0) + 1)

    def viewer_changed(self, event):
        # Manual viewer changes take precedence over synchronized playback.
        if self.time is not None and self.mode.value == "Evolving" and (
                self.v.run.times[event.new] != self.time):
            self.reset()

    def bounds(self):
        times = self.v.pf.times
        self.slider.param.update(start=float(times[0]) / 60, end=float(times[-1]) / 60)

    def show(self, t):
        self.setting = True
        try:
            self.slider.value = float(np.clip(t / 60, self.slider.start, self.slider.end))
        finally:
            self.setting = False

    def pause(self):
        self.epoch += 1
        if self.timer is not None:
            self.timer.stop()
            self.timer = None
        self.play.name = "Play"

    def cancel_render(self):
        v = self.v
        if self.pending == v.gen["3d"]:
            v.gen["3d"] += 1
            v.v3_status.object = "Playback render cancelled"
        self.pending = None

    def reset(self, redraw=True):
        self.pause()
        self.cancel_render()
        self.time = self.previous = None
        self.status.object = ""
        if redraw:
            self.v._par_redraw()

    def change_target(self, event):
        self.previous = None
        self.v._par_redraw()

    def change_mode(self, event):
        self.pause()
        if self.time is not None:
            self.seek(self.time)

    def change_speed(self, event):
        if self.timer is not None:
            self.timer.period = 1000 // event.new

    def scrub(self, event):
        if not self.setting:
            self.pause()
            self.seek(event.new * 60)

    def frames(self):
        v = self.v
        if self.mode.value == "Frozen":
            return v.pf.times
        times = np.asarray(v.run.times)
        return times[(times >= v.pf.times[0]) & (times <= v.pf.times[-1])]

    def seek(self, t):
        v = self.v
        self.cancel_render()
        if v.playing:
            v._on_play(None)
        if self.mode.value == "Evolving":
            frames = self.frames()
            if not len(frames):
                self.pause()
                self.status.object = "No overlapping field times"
                return
            t = frames[np.argmin(abs(frames - t))]
        self.time = float(np.clip(t, v.pf.times[0], v.pf.times[-1]))
        self.show(self.time)
        if self.mode.value == "Evolving":
            index = int(np.argmin(abs(np.asarray(v.run.times) - self.time)))
            v.tslider.value = index
            before = v.gen["3d"]
            # _refresh_panels requests the scene itself when 3D follow is on.
            # Reserve its generation before submission, including for inline jobs.
            self.pending = before + 1
            v._refresh_panels()
            if before == v.gen["3d"]:
                v.request_3d()
            self.busy_status = v.v3_status.object
        else:
            v.inspector.refresh(scene=True)
            if self.timer is not None:
                self.wait_for_paint()

    def step(self, direction, automatic=False):
        if not automatic:
            self.pause()
        frames = self.frames()
        t = self.time if self.time is not None else self.slider.value * 60
        i = np.searchsorted(frames, t + 1e-7, side="right") if direction > 0 else (
            np.searchsorted(frames, t - 1e-7) - 1)
        if 0 <= i < len(frames):
            self.seek(frames[i])
        else:
            self.pause()

    def toggle(self, event):
        if self.timer is not None:
            self.pause()
            return
        frames = self.frames()
        if not len(frames):
            self.status.object = "No overlapping field times"
            return
        t = self.time if self.time is not None else self.slider.value * 60
        if t >= frames[-1] - 1e-7 or self.time is None:
            self.seek(frames[0] if t >= frames[-1] - 1e-7 else t)
        epoch = self.epoch
        run = self.v.run

        def tick():
            if epoch != self.epoch or run is not self.v.run:
                return
            if self.v._closed or self.v.playing:
                self.pause()
                return
            if self.pending is not None:
                if (self.pending != self.v.gen["3d"] or
                        self.busy_status != self.v.v3_status.object):
                    self.pause()
                return
            if self.sent.value == self.painted.value:
                self.step(1, automatic=True)

        self.play.name = "Pause"
        self.wait_for_paint()
        self.timer = pn.state.add_periodic_callback(tick, period=1000 // self.speed.value)

    def scene_time(self, stamp):
        if self.time is None:
            self.show(stamp)
        elif self.mode.value == "Frozen":
            return self.time
        return stamp

    def track(self, trajs, stamp, t):
        v = self.v
        if self.follow.value == "Free":
            self.status.object = ""
            return
        ref = v.inspector.current if self.follow.value == "Inspected parcel" else None
        per = P.period(v.run)
        for name, e, tr in trajs:
            if ref:
                if ref[0] != e["id"]:
                    continue
                col = np.searchsorted(e["set"].ids, ref[1])
                tr = {k: a[:, col:col + 1] for k, a in tr.items()}
            elif self.follow.value != "Active set centroid" or name != v.par_list.value:
                continue
            xyz = P.heads(v.pf, v._par_moving(tr, stamp), t, v.par_interp.value, per)
            target = centroid(xyz, per)
            if target is None:
                break
            key = (e["id"], ref, v._par_frame_key())
            if self.previous is not None and key == self.previous[0]:
                delta = displacement(target, self.previous[1], per)
                if np.any(delta):
                    v._cam_live = translate(v._fig3d, v._cam_live, delta)
            self.previous = key, target
            self.status.object = "Tracking"
            return
        self.status.object = "Tracking suspended"
