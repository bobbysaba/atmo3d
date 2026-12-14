"""Transient volume editor in the CM1 scene drawer."""
from html import escape

import numpy as np
import panel as pn

from atmo3d import public
from atmo3d.viewer.fieldmenu import FieldSelect
from atmo3d.viewer.numinput import FloatInput
from . import parcel_scene, parcels as P


class VolumeEditor:
    trace = result = context = None
    generation = 0

    def __init__(self, viewer):
        self.viewer = v = viewer
        self.shape = pn.widgets.Select(name="Volume", options=["Box", "Cylinder", "Sphere"],
                                       width=120)
        self.pick = pn.widgets.Checkbox(name="Pick centre from surface or head")
        self.center = [FloatInput(name=f"Centre {c}", value=value, width=94)
                       for c, value in zip("xyz", (0., 0., 1.))]
        self.size = [FloatInput(name=name, value=value, width=94)
                     for name, value in zip(("Width x", "Depth y", "Height"), (4., 4., 2.))]
        self.radius = FloatInput(name="Radius", value=2., width=94)
        self.field = FieldSelect(name="Sample 3D field", width=285,
                                 value="", options={"No threshold": ""} | v.pf.grid_names())
        self.side = pn.widgets.Select(name="Keep", width=116,
                                      options={"At least": "min", "At most": "max"})
        self.threshold = FloatInput(name="Threshold", value=None, width=150)
        self.cap = v.par_cap.clone()
        self.sample = v.par_sample.clone()
        self.seed = v.par_seed.clone()
        self.status = pn.pane.HTML("", width=292)
        self.preview = pn.widgets.Button(name="Preview", width=90)
        self.apply = pn.widgets.Button(name="Apply", disabled=True, width=90,
                                       button_type="primary")
        cancel = pn.widgets.Button(name="Cancel", width=90)
        self.preview.on_click(self._preview)
        self.apply.on_click(self._apply)
        cancel.on_click(self.cancel)
        inputs = [self.shape, *self.center, *self.size, self.radius, self.field,
                  self.side, self.threshold, self.cap, self.sample, self.seed]
        for w in inputs:
            w.param.watch(self._edit, "value")
        self._edit()
        self.card = pn.Card(
            "Scene coordinates and lengths in km. Preview selects at the nearest parcel time.",
            pn.FlexBox(self.shape, self.pick, *inputs[1:], sizing_mode="stretch_width", align_items="flex-end"),
            self.status, pn.Row(self.preview, self.apply, cancel),
            title="Select in 3D", collapsed=True, width=332)
        self.card.param.watch(self.cancel, "collapsed")
        v.plot3d.param.watch(self._click, "click_data")

    def _edit(self, event=None):
        self.cancel()
        shape = self.shape.value
        self.size[0].visible = self.size[1].visible = shape == "Box"
        self.size[2].visible = shape != "Sphere"
        self.radius.visible = shape != "Box"
        self.seed.visible = self.sample.value == "random"
        field = self.field.value
        self.threshold.visible = self.side.visible = bool(field)
        if event is not None and event.obj is self.field:
            self.threshold.value = None
        if field:
            units = self.viewer.pf.units(field)
            self.threshold.name = f"Threshold ({units})" if units else "Threshold"

    def cancel(self, event=None):
        self.generation += 1
        self.result = self.context = None
        self.apply.disabled = True
        self.status.object = ""
        if event is not None:
            self.pick.value = False
        if self.trace is not None and len(self.trace.x):
            self.trace.update(x=[], y=[], z=[])

    def attach(self, fig):
        self.trace = None
        self.pick.value = False
        self.cancel()
        fig.add_scatter3d(x=[], y=[], z=[], mode="lines", meta="parcel-volume",
                          line=dict(color="#facc15", width=5), hoverinfo="skip",
                          showlegend=False)
        self.trace = fig.data[-1]
        a, b, c, d = self.viewer._s3["box"]
        self.center[0].value = (a + b) / 2
        self.center[1].value = (c + d) / 2

    def _click(self, event):
        v = self.viewer
        points = (event.new or {}).get("points") or []
        if not self.pick.value or not points or self.trace is None or v._s3 is None:
            return
        p = points[0]
        index, k = p.get("curveNumber"), p.get("pointNumber")
        if not isinstance(index, int) or not 0 <= index < len(v._fig3d.data):
            return
        tr = v._fig3d.data[index]
        # Panel drops array-valued surface indices but keeps x, y and z.
        # Plotly exaggerates the aspect ratio only. Heights are already km.
        if tr.type == "surface":
            xyz = [p.get(c) for c in "xyz"]
            if None in xyz or not parcel_scene.inside(*xyz, v._s3["box"], v._s3["ztop"]):
                return
        elif tr.type == "mesh3d" or str(tr.meta).startswith("parcelheads"):
            if not isinstance(k, int) or not 0 <= k < len(tr.x):
                return
            xyz = [getattr(tr, c)[k] for c in "xyz"]
        else:
            return  # leave streamline and pinned line clicks to core
        if None in xyz or not np.isfinite(xyz).all() or any(
                p.get(c) is not None and not np.isclose(p[c], value, atol=1e-3)
                for c, value in zip("xyz", xyz)):
            return
        for widget, value in zip(self.center, xyz):
            widget.value = float(value)
        self.pick.value = False
        v.plot3d.click_data = None
        self._preview()

    def current(self):
        v = self.viewer
        return (v.pf, id(v._s3), v._s3 and v._s3["t"], v._par_frame_key())

    def invalidate(self):
        if self.context is not None and self.context != self.current():
            self.cancel()

    def _preview(self, event=None):
        self.cancel()
        self.pick.value = False
        v = self.viewer
        if public.ACTIVE or v._s3 is None or self.trace is None:
            self.status.object = public.WHY if public.ACTIVE else "Render a scene first."
            return
        pf = v.pf
        t = float(v.run.times[v._s3["t"]])
        ti = pf.nearest(t)
        delta = v._par_shift(t)
        shift = (0., 0.) if delta is None else tuple(float(d[ti]) for d in delta)
        try:
            center = [float(w.value) for w in self.center]
            size = [float(w.value) if w.visible else 1. for w in self.size]
            radius = float(self.radius.value) if self.radius.visible else 1.
            rule, (x, y, z) = parcel_scene.volume(self.shape.value, center, size, radius, shift)
            rule.update(t=t, cap=self.cap.value, sample=self.sample.value, seed=self.seed.value or 0)
            if self.field.value:
                value = self.threshold.value
                if value is None or not np.isfinite(value):
                    raise ValueError("Enter a finite field threshold.")
                rule["where"] = [{"var": self.field.value, self.side.value: value}]
            rule = P.normalize(rule)
        except (ValueError, TypeError) as exc:
            self.status.object = escape(str(exc))
            return
        self.trace.update(x=x, y=y, z=z)
        physical = np.asarray(center) + [*shift, 0.]
        coords = ", ".join(f"{c:.4f}" for c in physical)
        label = (f"Scene {t / 60:g} min · selection {pf.times[ti] / 60:g} min"
                 f"<br>Grid centre ({coords}) km<br>")
        self.status.object = label + "Counting…"
        self.context = self.current()
        generation = self.generation

        def done(result):
            if generation != self.generation or self.context != self.current():
                return
            if isinstance(result, Exception):
                self.status.object = label + escape(str(result))
                return
            self.result = result
            self.status.object = label + f"{result.matched:,} matched · {len(result):,} retained"
            self.apply.disabled = not len(result)

        def job():
            if generation != self.generation:
                return
            try:
                result = P.select(pf, rule)
            except Exception as exc:
                result = exc
            v._schedule(lambda: done(result))

        v.pools["par"].submit(job)

    def _apply(self, event):
        self.invalidate()
        if not self.result:
            return
        v, ps = self.viewer, self.result
        self.cancel(event)
        v._par_n += 1
        ps.name = f"set {v._par_n}"
        v._par_add(ps)
