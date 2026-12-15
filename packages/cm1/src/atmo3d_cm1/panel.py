"""Parcels: the Parcels panel (choosing parcels, named sets, saving and loading them,
a plot of their values) and their trajectories on the map, the cross-section and in
the 3D view, with heads at the shown time; a set's trajectories exported to netCDF or
CSV (atmo3d_cm1/parcels.py, export_set; in the "pexp" pool, with progress and Stop).

Parcels are chosen on the map at one parcel time (the shown time or the first one): a
click picks those within a radius, a dragged box those inside it; a height range,
a value range of a parcel variable and a cap apply to both (atmo3d_cm1/parcels.py, select).
Each choice is a named set, drawn in its own colour or coloured by a parcel variable;
trajectories over all parcel times, up to the shown time or the last minutes of it,
and heads where the parcels are at the shown time (between parcel times: interpolated).
On the cross-section: the parcels within a distance of its line, projected onto it
(the parts of their tails near it, or the whole tails of those near it now), at the
section's own time.  In the 3D view: their tails and heads inside the 3D region, at the
scene's time.  Tails can be seen from a frame moving with the tracked storm or at a set
motion (atmo3d_cm1/parcels.py, frame_shift), the same as the grid at the time drawn.  The
plot: a variable over the parcel times (each parcel, the mean or median, a band), two
variables against each other at the shown time, or the picked set's w budget (rates or
integrated since the set's time).
Selections and trajectory reads run in the "par" pool.

A mixin of the Viewer (atmo3d/viewer/app.py): its methods use the Viewer's widgets and state."""

import os
import time as _time
import traceback
from collections import OrderedDict
from functools import partial
from html import escape
from uuid import uuid4

import numpy as np
import panel as pn
from bokeh.models import (ColorBar, ColumnDataSource, HoverTool, Legend, LegendItem,
                          LinearColorMapper, Span)
from bokeh.plotting import figure
from bokeh.transform import transform

from atmo3d import config, public
from atmo3d.core import export as ex, series as ser
from . import parcel_scene as scene
from .parcel_analysis import Analysis
from .parcel_inspect import Inspector
from .parcel_playback import Playback
from . import parcel_setup
from .parcel_volume import VolumeEditor
from . import parcels as P
from atmo3d.core.fields import palette
from atmo3d.core.volume3d import floor_colorscale
from atmo3d.theme import BG, GRID, MUTED, TEXT
from atmo3d.viewer.fieldmenu import FieldSelect
from atmo3d.viewer.numinput import FloatInput
from atmo3d.viewer.ui import _bokeh, _html, style_fig

SET_COLORS = ("#f472b6", "#a3e635", "#38bdf8", "#fb923c", "#c084fc", "#facc15")
MAX_SEGMENTS = 200_000  # per redraw: longer windows are drawn at every n-th parcel time
MAX_3D_POINTS = 300_000  # in the 3D view, likewise
MAX_PREVIEW_SEGMENTS = 1_000  # combined tube and arrow geometry
MAX_PLOT_LINES = 300  # per set on the plot: every n-th parcel beyond that
EMPTY_SEG = dict(x0=[], y0=[], x1=[], y1=[], width=[], alpha=[], color=[], val=[])
EMPTY_HEAD = dict(x=[], y=[], z=[], alpha=[], color=[], val=[], pid=[], set=[])
BUDGET_COLORS = {"dwdt": TEXT, "b": "#f87171", "vpg": "#60a5fa", "wres": MUTED}
BANDS = {"No band": "", "Min to max": "minmax", "10–90th percentile": "p10p90",
         "25–75th percentile": "p25p75", "Mean ± 1 sd": "sd"}


class ParcelsPanel:
    pf = None  # the run's ParcelFile (None: no parcel output)
    _par_key = None  # what the drawn trajectories show (redrawn only when it changes)
    _par_added = 0  # parcel sets added and drawn so far (tests wait for it)
    _par_xs_t = None  # model time (s) of the cross-section shown
    _par_xs_key = _par_3d_key = _pp_key = None  # (likewise, on the section, in 3D, plot)
    _par_busy = None  # current background trajectory request
    _pexp_built = False  # (the export row's widgets are made when it first opens)
    _pexp_auto = None  # the export path last filled in (replaced while not edited)
    _par_setup_key = None  # (the parcel file the Setup tab describes)

    def _build_parcels(self):
        self.pf = P.for_run(self.run, self.F)
        self.psets = OrderedDict()  # name lookup also used by Items and figure sources
        self._par_solo = None
        self._par_sync = False
        self._par_thinned = {}
        self._par_n = 0
        pf = self.pf
        run_motion = (self.run.umove, self.run.vmove)
        pvars = {} if pf is None else {
            f"{n} ({pf.units(n)})" if pf.units(n) else n: n for n in pf.vars
            if n not in ("mtime",)}
        self.par_pick = pn.widgets.RadioButtonGroup(
            options={"Click a point": "Parcels", "Drag a box": "Parcel box"},
            value="Parcels", button_type="primary", button_style="outline",
            margin=(5, 10, 8, 4), description="What a click on the map chooses")
        self.par_radius = FloatInput(name="Radius (km)", value=2.0, start=0.01, step=0.5,
                                     width=90, description="A click picks the parcels "
                                                           "within this radius")
        self.par_sphere = pn.widgets.Checkbox(name="Spherical radius")
        self.par_center_z = FloatInput(name="Centre z (km)", value=1., step=0.25,
                                       width=110, visible=False)
        self.par_sphere.param.watch(
            lambda ev: setattr(self.par_center_z, "visible", ev.new), "value")
        self.par_z0 = FloatInput(name="From z (km)", value=None, start=0.0, step=0.25,
                                 width=90, description="Only parcels at or above this "
                                                       "height (above sea level); empty: any")
        self.par_z1 = FloatInput(name="To z (km)", value=None, start=0.0, step=0.25,
                                 width=90, description="Only parcels at or below this "
                                                       "height; empty: any")
        self.par_at = pn.widgets.Select(
            name="Choose at", options={"Shown time": "now", "First parcel time": "first"},
            value="now", width=140,
            description="The parcel time the choice is made at: the one nearest the shown "
                        "time, or the first (where parcels are seeded)")
        filters = {"": {"(any value)": ""}, "Parcel output": pvars}
        if pf is not None and (derived := P.derived_choices(pf)):
            filters["Derived fields"] = derived
        self.par_var = FieldSelect(name="Where", groups=filters,
                                   value="", width=150,
                                   description="Only parcels whose value of this "
                                               "variable is in Min–Max")
        self.par_vmin = FloatInput(name="Min", value=None, width=80, visible=False)
        self.par_vmax = FloatInput(name="Max", value=None, width=80, visible=False)
        self.par_conditions = pn.Column(margin=0, sizing_mode="stretch_width")
        self.par_more = pn.widgets.Button(name="Add AND condition")
        self.par_more.on_click(self._par_condition)
        self.par_within = pn.widgets.Checkbox(name="Limit map picks to active set")
        self.par_refine = pn.widgets.Button(name="Refine active set",
            description="Create a new set using the height and value filters without a map pick")
        self.par_refine.on_click(lambda ev: self._par_choose(refine=True))
        self.par_cap = pn.widgets.IntInput(name="At most (0 = all)", value=2000, start=0, step=500,
                                           width=120, description="Keep at most this many "
                                                                 "of the parcels chosen")
        self.par_sample = pn.widgets.Select(
            name="Keeping", options={"Every n-th": "stride", "A random sample": "random"},
            value="stride", width=140)
        self.par_seed = pn.widgets.IntInput(name="Random seed", value=0, start=0,
                                            width=110, visible=False)
        self.par_sample.param.watch(
            lambda ev: setattr(self.par_seed, "visible", ev.new == "random"), "value")
        self.par_status = _html()
        self.par_list = pn.widgets.Select(name="Sets", options=[], width=220)
        self.par_visible = pn.widgets.Checkbox(name="Visible", value=True)
        self.par_solo = pn.widgets.Toggle(name="Solo", width=70)
        self.par_duplicate = pn.widgets.Button(name="Duplicate", icon="copy")
        self.par_swatch = pn.widgets.ColorPicker(name="Set colour", value=SET_COLORS[0], width=90)
        self.par_population = _html()
        self.par_remove = pn.widgets.Button(name="Delete", icon="trash", button_type="light",
                                            height=32, margin=(5, 4), disabled=True)
        self.par_rename = pn.widgets.TextInput(name="Name", width=160, disabled=True)
        self.par_save = pn.widgets.Button(
            name="Save set", icon="device-floppy", button_type="primary",
            button_style="outline", height=32, margin=(5, 4), disabled=True,
            description="Save the set's parcels under the run's exports folder (parcels/)")
        self.par_export = pn.widgets.Button(
            name="Export set", icon="file-export", button_type="light",
            button_style="outline", height=32, margin=(5, 4), disabled=True,
            description="Write the set's trajectories (positions and values at every "
                        "parcel time) to netCDF or CSV")
        self.par_exp_box = pn.Column(visible=False, margin=0, sizing_mode="stretch_width")
        self.par_saved = pn.widgets.Select(name="Saved sets", options={}, width=200)
        self.par_load = pn.widgets.Button(name="Load", icon="folder-open",
                                          button_type="primary", button_style="outline",
                                          height=32, margin=(5, 4))
        self.par_color = FieldSelect(
            name="Colour by", groups=P.var_choices(pf, {"Set colour": ""}),
            value="z" if "z" in pvars.values() else "", width=150,
            description="A variable of the parcel output, or a 3D field sampled at the "
                        "parcels (between 3D outputs: interpolated in time)")
        self.par_cmap = pn.widgets.Select(name="Colormap", value="viridis", width=120,
                                          options=["viridis", "plasma", "turbo",
                                                   "RdBu_r", "coolwarm", "magma"])
        self.par_window = pn.widgets.Select(
            name="Tails", options={"All parcel times": "all", "Up to the shown time": "until",
                                   "Last minutes": "last", "None (heads only)": "none",
                                   "Before selection": "backward", "After selection": "forward",
                                   "Around selection": "around"},
            value="until", width=170)
        self.par_minutes = FloatInput(name="Minutes", value=10.0, start=0.0, step=5.0,
                                      width=80, visible=False)
        self.par_after = FloatInput(name="After (min)", value=10., start=0., step=5.,
                                     width=100, visible=False)
        self.par_heads = pn.widgets.Checkbox(name="Heads at the shown time", value=True,
                                             margin=(5, 10, 14, 10))
        self.par_interp = pn.widgets.Checkbox(
            name="Between parcel times: interpolate", value=True, margin=(5, 10, 14, 10))
        self.par_width = FloatInput(name="Line width", value=1.0, start=0.2, step=0.2,
                                    width=80)
        self.par_frame = pn.widgets.Select(
            name="Seen from", value="grid", width=190,
            options={"The grid (as the map)": "grid", "Moving with the tracked storm": "track",
                     "Moving at a motion": "motion"},
            description="Tails relative to the storm: each point moved back by how far the "
                        "storm went between its time and the shown time (the heads stay "
                        "where they are now)")
        self.par_fu = FloatInput(name="u (m/s)", value=run_motion[0], width=80, visible=False,
                                 description="Ground-relative motion of the frame")
        self.par_fv = FloatInput(name="v (m/s)", value=run_motion[1], width=80, visible=False,
                                 description="Ground-relative motion of the frame")
        self.par_alpha = pn.widgets.FloatSlider(name="Opacity", start=0.1, end=1.0,
                                                step=0.05, value=0.7, width=120)
        # on the cross-section and in the 3D view
        self.par_xs_within = FloatInput(
            name="Section ± (km)", value=1.0, start=0.0, step=0.5, width=100,
            description="On the cross-section: the parcels at most this far from its line, "
                        "drawn where they project onto it")
        self.par_xs_tails = pn.widgets.Select(
            name="Tails on the section", value="near", width=210,
            options={"Their parts near it": "near", "Whole, of parcels near it now": "whole"})
        self.par_3d = pn.widgets.Checkbox(name="In the 3D view", value=True,
                                          margin=(5, 10, 14, 10))
        self.par_render = pn.widgets.Select(
            name="Active set in 3D", width=200, value="lines",
            options={"Lines": "lines", "Particles (heads only)": "particles",
                     "Fading tails": "fade", "Tubes (preview)": "tubes",
                     "Direction arrows (preview)": "arrows"})
        self.par_scene_info = _html("Render a scene to see parcel counts and time.")
        # the plot
        names = list(pvars.values())
        kinds = {"Over time": "time", "Two variables now": "scatter"}
        if pf is not None and pf.has_budget():
            kinds["w budget"] = "budget"
        self.par_plot_kind = pn.widgets.RadioButtonGroup(
            options=kinds, value="time", button_type="primary", button_style="outline",
            margin=(5, 10, 8, 4))
        self.par_plot_y = FieldSelect(
            name="Plot", groups=P.var_choices(pf), width=150,
            value=next((n for n in ("w", "z") if n in names), names[0] if names else None))
        self.par_plot_x = FieldSelect(
            name="Against", groups=P.var_choices(pf), width=150, visible=False,
            value=next((n for n in ("th", "b", "z") if n in names), names[0] if names
                       else None))
        self.par_plot_each = pn.widgets.Checkbox(name="Each parcel", value=True,
                                                 margin=(5, 10, 14, 10))
        self.par_plot_mid = pn.widgets.Select(
            name="Centre", options={"Mean": "mean", "Median": "median", "None": ""},
            value="mean", width=100)
        self.par_plot_band = pn.widgets.Select(name="Band", options=BANDS, value="p10p90",
                                               width=160)
        self.par_plot_int = pn.widgets.Checkbox(
            name="Integrated since the set's time", value=False, visible=False,
            margin=(5, 10, 14, 10))
        self.par_info = _html(self._par_info())
        self._par_glyphs()
        self._par_plot_fig()
        self.playback = Playback(self) if pf is not None else None
        self.inspector = Inspector(self) if pf is not None else None
        self.analysis = Analysis(self) if pf is not None else None
        self._par_saved_options()
        self.par_var.param.watch(self._on_par_var, "value")
        self._par_controls = dict(color=self.par_swatch, visible=self.par_visible,
                                  width=self.par_width, alpha=self.par_alpha,
                                  render=self.par_render, heads=self.par_heads, window=self.par_window,
                                  minutes=self.par_minutes, after=self.par_after)
        for field, widget in self._par_controls.items():
            widget.param.watch(partial(self._par_edit, field), "value")
        self.par_solo.param.watch(self._on_par_solo, "value")
        self.par_duplicate.on_click(self._par_duplicate)
        self._par_list_options()
        self.par_frame.param.watch(self._on_par_frame, "value")
        self.par_pick.param.watch(
            lambda e: self.mode.set(e.new) if self.mode.value in ("Parcels", "Parcel box")
            else None, "value")
        for w in (self.par_color, self.par_cmap, self.par_interp,
                  self.par_xs_within, self.par_xs_tails,
                  self.par_fu, self.par_fv,
                  self.par_3d, self.par_plot_y, self.par_plot_x, self.par_plot_each,
                  self.par_plot_mid, self.par_plot_band, self.par_plot_int):
            w.param.watch(lambda e: self._par_redraw(), "value")
        self.par_plot_kind.param.watch(self._on_par_plot_kind, "value")
        self.par_list.param.watch(self._on_par_pick, "value")
        self.par_remove.on_click(lambda e: self._par_drop(self.par_list.value))
        self.par_rename.param.watch(self._on_par_rename, "value")
        self.par_save.on_click(self._on_par_save)
        self.par_load.on_click(self._on_par_load)
        self.par_export.on_click(self._on_par_export)

    def _ext_modals(self):
        """Floating 3D drawer, alongside the workspace via the dialog hook."""
        dialogs = tuple(super()._ext_modals())
        if self.pf is None:
            return dialogs

        # Each location needs its own Panel model. Keep the original widgets
        # authoritative so both editors use the same callbacks and session state.
        def mirror(widget):
            copy = widget.clone()
            widget.link(copy, disabled="disabled", visible="visible", name="name")
            if widget is self.par_list:
                widget.link(copy, options="options")
            if isinstance(widget, pn.widgets.Button):
                copy.on_click(lambda ev: setattr(widget, "clicks", widget.clicks + 1))
            else:
                widget.link(copy, value="value", bidirectional=True)
            return copy

        info = self.par_scene_info.clone()
        self.par_scene_info.link(info, object="object")
        controls = pn.FlexBox(
            *(mirror(w) for w in (
                self.par_3d, self.par_list, self.par_visible, self.par_solo,
                self.par_render, self.par_heads, self.par_swatch, self.par_width,
                self.par_alpha, self.par_window, self.par_minutes, self.par_after,
                self.par_color, self.par_cmap, self.par_interp, self.par_frame,
                self.par_fu, self.par_fv, self.par_rename, self.par_duplicate, self.par_remove)),
            flex_wrap="wrap", align_items="flex-end", sizing_mode="stretch_width")
        self.plot3d.param.watch(self.inspector.click, "click_data")
        self.par_volume = VolumeEditor(self)
        self.par_drawer = pn.Card(
            info, controls, self.playback.controls, self.inspector.controls(), self.par_volume.card,
            title="Parcels", collapsed=True, width=368, margin=0,
            visible=self.workspace.value == "3D",
            styles={"left": "16px", "bottom": "88px", "z-index": "21",
                    "background": BG, "max-height": "65vh", "overflow-y": "auto"})
        self.par_drawer.param.watch(self.par_volume.cancel, ["collapsed", "visible"])
        self.workspace.param.watch(
            lambda ev: setattr(self.par_drawer, "visible", ev.new == "3D"), "value")
        # the inspected and pinned parcels' card, kept clear of the streamline card
        self.workspace.param.watch(self.inspector.place_card, "value")
        self.sl_card.param.watch(self.inspector.place_card, "visible")
        self.sl_big.param.watch(self.inspector.place_card, "value")
        return dialogs + (self.par_drawer, self.inspector.card)

    def _par_layout(self):
        """The Parcels tab."""
        def row(*widgets):
            return pn.FlexBox(*widgets, flex_wrap="wrap", align_items="flex-end",
                              gap="0 4px", sizing_mode="stretch_width")

        select = pn.Column(
            _html("Click a point or drag a box on the map to add a set. "
                  "Refine creates a new set from the active set using height and value "
                  "filters. All conditions must match before sampling."),
            row(self.par_pick, self.par_radius, self.par_sphere, self.par_center_z),
            row(self.par_at, self.par_z0, self.par_z1),
            row(self.par_var, self.par_vmin, self.par_vmax), self.par_conditions,
            row(self.par_more, self.par_cap, self.par_sample, self.par_seed),
            row(self.par_within, self.par_refine),
            row(self.par_saved, self.par_load))
        display = pn.Column(
            _html("Active set · Choose Set colour under Colour by to see solid colours."),
            row(self.par_swatch, self.par_window, self.par_minutes, self.par_after, self.par_width,
                self.par_alpha, self.par_heads),
            _html("Fixed tails use the selection time, or the first parcel time "
                  "for IDs without a selection time. Heads follow the shown time."),
            _html("Shared across sets"),
            row(self.par_color, self.par_cmap, self.par_interp, self.par_frame,
                self.par_fu, self.par_fv, self.par_xs_within, self.par_xs_tails),
            pn.Card(row(self.par_3d, self.par_render), self.par_scene_info,
                    _html("Particles always show heads. Tails fade toward earlier samples. "
                          "Above 1,000 preview segments the scene uses lines."),
                    title="3D parcels", sizing_mode="stretch_width"))
        analyze = pn.Column(
            *([self.analysis.card] if self.analysis else []),
            _html("Statistics use all parcels in each visible set. Budgets use the active set."),
            row(self.par_plot_kind, self.par_plot_y, self.par_plot_x, self.par_plot_each,
                self.par_plot_mid, self.par_plot_band, self.par_plot_int), self.par_plot)
        export = pn.Column(_html("Save or export all parcels in the active set."),
                           row(self.par_save, self.par_export), self.par_exp_box)
        self.par_setup = _html('<div class="cv-hint">Reading the parcel setup…</div>',
                               sizing_mode="stretch_width")
        self.par_tabs = pn.Tabs(("Select", select), ("Display", display),
                                ("Analyze", analyze), ("Export", export),
                                ("Setup", self.par_setup), sizing_mode="stretch_width")
        self.par_tabs.param.watch(lambda ev: self._par_setup_load(), "active")
        return pn.Column(
            row(self.par_list, self.par_rename, self.par_visible, self.par_solo,
                self.par_duplicate, self.par_remove),
            self.par_population, self.par_status,
            *([self.inspector.controls(map_mode=True)] if self.inspector else []),
            self.par_tabs, self.par_info, scroll="y-auto", sizing_mode="stretch_both")

    def _par_info(self, now=""):
        pf = self.pf
        if pf is None:
            if getattr(self.run, "traced_parcels", False):  # (turned off: why)
                from . import trajcalc
                return f'<div class="cv-hint">{trajcalc.off(self.run)}</div>'
            return ('<div class="cv-hint">This run has no parcel output (files named like '
                    'the <code>parcel_glob</code> setting, cm1out_pdata*.nc).</div>')
        run = self.run
        if hasattr(pf, "describe"):  # (traced by atmo3d)
            now = " " + pf.describe() + now
        t0, t1 = pf.times[0], pf.times[-1]
        dt = np.median(np.diff(pf.times)) if pf.nt > 1 else 0.0
        files = f" in {len(pf.paths)} files" if len(pf.paths) > 1 else ""
        lab = lambda s: f"{int(s) // 3600}:{int(s) % 3600 // 60:02d}:{int(s) % 60:02d}"  # noqa: E731
        inside = int(((run.times >= t0 - 0.5) & (run.times <= t1 + 0.5)).sum())
        return (f'<div class="cv-hint">{pf.n:,} parcels{files}, {pf.nt} times '
                f'{lab(t0)}–{lab(t1)} (every {dt:g} s); {inside} of the {len(run.times)} 3D '
                f'outputs fall in that span.{now}</div>')

    # ------------------------------------------------------------------ glyphs
    def _par_glyphs(self):
        fig = self.fig
        self.par_mapper = LinearColorMapper(palette=palette("viridis"), low=0, high=1)
        self.par_seg_src = ColumnDataSource(dict(EMPTY_SEG))
        self.par_seg = fig.segment("x0", "y0", "x1", "y1", source=self.par_seg_src,
                                   line_color="color", line_width="width", line_alpha="alpha")
        self.par_head_src = ColumnDataSource(dict(EMPTY_HEAD))
        self.par_head = fig.scatter("x", "y", source=self.par_head_src, size=6,
                                    fill_color="color", fill_alpha="alpha",
                                    line_alpha="alpha", line_color=BG, line_width=0.5)
        fig.add_tools(HoverTool(renderers=[self.par_head], tooltips=[
            ("parcel", "@set #@pid"), ("z", "@z{0.000} km"), ("value", "@val{0.000}")]))
        self.par_cbar = ColorBar(color_mapper=self.par_mapper, width=10, padding=6,
                                 title="", title_text_color=MUTED,
                                 title_text_font_size="11px", title_text_font_style="normal",
                                 background_fill_color=BG, major_label_text_color=MUTED,
                                 major_tick_line_color=None, bar_line_color=None,
                                 visible=False)
        fig.add_layout(self.par_cbar, "right")
        # on the cross-section: s along it, z (km)
        xf = self.xs_fig
        self.par_xs_src = ColumnDataSource(dict(EMPTY_SEG))
        self.par_xs_seg = xf.segment("x0", "y0", "x1", "y1", source=self.par_xs_src,
                                     line_color="color", line_width="width", line_alpha="alpha")
        self.par_xs_head_src = ColumnDataSource(dict(EMPTY_HEAD))
        self.par_xs_head = xf.scatter("x", "y", source=self.par_xs_head_src, size=6,
                                      fill_color="color", fill_alpha="alpha",
                                      line_alpha="alpha", line_color=BG, line_width=0.5)
        xf.add_tools(HoverTool(renderers=[self.par_xs_head], tooltips=[
            ("parcel", "@set #@pid"), ("z", "@z{0.000} km"), ("value", "@val{0.000}")]))

    def _par_plot_fig(self):
        """The plot under the panel: lines over time (each parcel, centre, band) or a
        scatter of two variables at the shown time."""
        fig = figure(sizing_mode="stretch_width", height=300, x_axis_label="time (min)",
                     tools="pan,wheel_zoom,box_zoom,reset,save", y_axis_label="")
        style_fig(fig)
        fig.toolbar.autohide = True
        self.pp_band = ColumnDataSource(dict(xs=[], ys=[], color=[]))
        fig.patches("xs", "ys", source=self.pp_band, fill_color="color", fill_alpha=0.2,
                    line_color=None)
        self.pp_each = ColumnDataSource(dict(xs=[], ys=[], color=[]))
        fig.multi_line("xs", "ys", source=self.pp_each, line_color="color", line_alpha=0.25,
                       line_width=1.0)
        self.pp_mid = ColumnDataSource(dict(xs=[], ys=[], color=[], name=[]))
        mid = fig.multi_line("xs", "ys", source=self.pp_mid, line_color="color",
                             line_width=2.5)
        self.pp_scat = ColumnDataSource(dict(x=[], y=[], color=[], pid=[], set=[]))
        sc = fig.scatter("x", "y", source=self.pp_scat, size=4, fill_color="color",
                         fill_alpha=0.7, line_color=None)
        fig.add_tools(HoverTool(renderers=[mid], tooltips=[("", "@name")]),
                      HoverTool(renderers=[sc], tooltips=[("parcel", "@set #@pid"),
                                                          ("x, y", "@x{0.000}, @y{0.000}")]))
        self.pp_bud, self.pp_bud_items = {}, {}  # (the w budget: a line per term)
        for name, col in BUDGET_COLORS.items():
            src = self.pp_bud[name] = ColumnDataSource(dict(x=[], y=[]))
            ln = fig.line("x", "y", source=src, line_color=col, line_width=2.5,
                          line_dash="dashed" if name == "wres" else "solid")
            self.pp_bud_items[name] = LegendItem(label=name, renderers=[ln])
        fig.add_layout(Legend(items=list(self.pp_bud_items.values()), visible=False, location="top_left",
                              click_policy="hide", background_fill_color=BG,
                              background_fill_alpha=0.75, border_line_color=GRID,
                              label_text_color=TEXT, label_text_font_size="11px",
                              spacing=0, padding=4))
        self.pp_now = Span(location=float(self.run.times[self.t]) / 60.0, dimension="height",
                           line_color="#fbbf24", line_width=1.5, line_alpha=0.7)
        fig.add_layout(self.pp_now)
        self.pp_fig = fig
        # a fixed height the column can't squeeze: the plot shows up after the panel was
        # laid out, and shrunk to the room left it was cut off rather than scrolled to
        self.par_plot = _bokeh(fig, sizing_mode="stretch_width", height=300,
                               styles={"flex": "0 0 auto"}, visible=self.pf is not None)

    # ------------------------------------------------------------------ choosing
    def _par_condition(self, ev):
        var = self.par_var.clone(name="AND", value="")
        low = self.par_vmin.clone(value=None, visible=False)
        high = self.par_vmax.clone(value=None, visible=False)
        remove = pn.widgets.Button(name="Remove condition", icon="minus")
        row = pn.FlexBox(var, low, high, remove, flex_wrap="wrap", align_items="flex-end")

        def show_bounds(event):
            low.visible = high.visible = bool(event.new)

        var.param.watch(show_bounds, "value")
        remove.on_click(lambda event: self.par_conditions.remove(row))
        self.par_conditions.append(row)

    def _on_par_var(self, ev):
        self.par_vmin.visible = self.par_vmax.visible = bool(ev.new)

    def _on_par_plot_kind(self, ev):
        self._par_plot_opts()
        self._par_redraw()

    def _par_plot_opts(self):
        kind = self.par_plot_kind.value
        self.par_plot_x.visible = kind == "scatter"
        self.par_plot_y.visible = kind != "budget"
        self.par_plot_each.visible = kind == "time"
        self.par_plot_mid.visible = self.par_plot_band.visible = kind in ("time", "budget")
        self.par_plot_int.visible = kind == "budget"

    def _on_par_frame(self, ev):
        """A set motion starts from the soundings' storm motion (while not typed in)."""
        motion = ev.new == "motion"
        self.par_fu.visible = self.par_fv.visible = motion
        if motion and (self.par_fu.value, self.par_fv.value) == (self.run.umove,
                                                                  self.run.vmove):
            try:
                u, v = self._storm_motion()
                self.par_fu.value, self.par_fv.value = round(float(u), 2), round(float(v), 2)
            except Exception:  # noqa: BLE001  (no sounding storm motion: keep umove, vmove)
                pass
        if self._pexp_built:
            self._pexp_update()
        self._par_redraw()

    def _par_frame_key(self):
        """What the moving frame depends on besides its reference time."""
        f = self.par_frame.value
        if f == "motion":
            return (f, self.par_fu.value, self.par_fv.value)
        if f == "track":
            return (f, tuple((t, fx["x"], fx["y"]) for t, fx in sorted(self.fixes.items())))
        return (f,)

    def _par_moving(self, tr, t):
        """Trajectories tr seen from the chosen frame, the same as the grid at time t."""
        return P.moving(tr, self._par_shift(t))

    def _par_shift(self, t):
        return P.frame_shift(self.pf, self.run, t, self.par_frame.value,
                              (self.par_fu.value or 0.0, self.par_fv.value or 0.0),
                              self.fixes)

    def _par_edit(self, field, ev):
        if field == "window":
            self.par_minutes.visible = ev.new in ("last", "backward", "around")
            self.par_minutes.name = "Minutes" if ev.new == "last" else "Before (min)"
            self.par_after.visible = ev.new in ("forward", "around")
        e = self.psets.get(self.par_list.value)
        if self._par_sync or e is None:
            return
        e[field] = ev.new
        if field == "visible" and self._par_solo == e["id"]:
            self._par_solo = None
            self._par_sync_controls()
        self._par_redraw()
        if field == "color":
            self._update_items()

    def _on_par_solo(self, ev):
        if self._par_sync or self.par_list.value not in self.psets:
            return
        self._par_solo = self.psets[self.par_list.value]["id"] if ev.new else None
        self._par_redraw()

    def _par_shown(self, e):
        return e["id"] == self._par_solo if self._par_solo else e["visible"]

    def _par_duplicate(self, ev):
        e = self.psets.get(self.par_list.value)
        if e is None:
            return
        ps = e["set"]
        copy = P.ParcelSet(ps.ids, ps.name + " copy", ps.rule, ps.matched, ps.provenance)
        self._par_add(copy, style=e)

    def _par_rule(self):
        z0, z1 = self.par_z0.value, self.par_z1.value
        rule = dict(cap=int(self.par_cap.value or 0), sample=self.par_sample.value,
                    t=None if self.par_at.value == "first" else float(self.run.times[self.t]))
        if z0 is not None or z1 is not None:
            rule["z"] = [-1e9 if z0 is None else z0, 1e9 if z1 is None else z1]
        if rule["sample"] == "random":
            rule["seed"] = int(self.par_seed.value or 0)
        rows = [(self.par_var, self.par_vmin, self.par_vmax)]
        rows.extend(row.objects[:3] for row in self.par_conditions)
        rule["where"] = [dict(var=var.value, min=lo.value, max=hi.value)
                         for var, lo, hi in rows if var.value and
                         (lo.value is not None or hi.value is not None)]
        return rule

    def _par_choose(self, x=None, y=None, box=None, *, refine=False):
        """Map pick in physical km, or refine without an additional map constraint."""
        if self.pf is None:
            return
        source = None
        if x is not None and self.inspector.map_pick.value:
            self.inspector.nearest(x, y)
            return
        if refine or self.par_within.value:
            source = self.psets.get(self.par_list.value)
            if source is None:
                return
        rule = self._par_rule()
        if box is not None:
            x0, x1, y0, y1 = box
            rule["box"] = [min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)]
        elif not refine:
            center = [x, y]
            if self.par_sphere.value:
                center.append(float(self.par_center_z.value or 0))
            rule["near"] = [*center, float(self.par_radius.value or 1.0)]
        self._par_n += 1
        self._show_panel(True, "Parcels")
        self.request_parcels(rule, f"set {self._par_n}", source=source)

    def request_parcels(self, rule, name, color=None, *, source=None):
        """Select (in the par pool), read the trajectories, then add the set."""
        if public.ACTIVE:  # (trajectories work through the whole run: not in a demo)
            self.par_status.object = f'<div class="cv-status">{public.WHY}</div>'
            return
        self.gen["par"] += 1
        g = self.gen["par"]
        what = ("Tracing trajectories through the 3D winds (once)…"
                if getattr(self.pf, "traced", True) is False else "Choosing parcels…")
        self.par_status.object = f'<div class="cv-status"><span class="busy">{what}</span></div>'
        self.pools["par"].submit(self._par_job, self.pf, rule, name, color, g, source)

    def _par_job(self, pf, rule, name, color, g, source):
        if g != self.gen["par"] or pf is not self.pf:
            return
        try:
            if source is None:
                ps = P.select(pf, rule, name)
            else:
                ps = P.select(pf, rule, name, source=source["set"])
                ps.provenance["layer"] = source["id"]
            names = self._par_names()
            if len(ps):
                pf.trajectories(ps, names, self._par_progress(ps, names))
            res = ps
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            res = e

        def apply():
            if pf is self.pf and (source is None or any(e is source for e in self.psets.values())):
                self._par_add(res, color, g)
        self._schedule(apply)

    def _par_progress(self, ps, names):
        """progress(done, total) for sampling 3D fields along the set's trajectories."""
        what = ", ".join(self.pf.long_name(n) for n in names if P.grid_field(n))
        if not what:
            return None

        pf, generation = self.pf, self.gen["par"]

        def show(done, total):
            def update():
                if pf is self.pf and generation == self.gen["par"]:
                    self.par_status.object = (
                        f'<div class="cv-status"><span class="busy">{escape(ps.name)}: '
                        f'sampling {escape(what)} at the parcels, 3D output '
                        f'{done} of {total}…</span></div>')
            self._schedule(update)
        return show

    def _par_failed(self, e):
        self.par_status.object = (f'<div class="cv-status" style="color:#f87171">'
                                  f'Could not read the parcels\' values: {e}</div>')

    def _par_names(self):
        """The trajectory variables drawn: positions, the colour and the plotted ones."""
        extra = [self.par_color.value, self.par_plot_y.value]
        if self.par_plot_kind.value == "scatter":
            extra.append(self.par_plot_x.value)
        elif self.par_plot_kind.value == "budget":
            extra += list(P.BUDGET_NEEDS) + list(P.BUDGET)
        return P.POS + tuple(dict.fromkeys(n for n in extra if n and n not in P.POS))

    def _par_add(self, ps, color=None, g=None, *, style=None, layer_id=None, defer=False):
        if g is not None and g != self.gen["par"]:
            return
        if isinstance(ps, Exception):
            self.par_status.object = (f'<div class="cv-status" style="color:#f87171">'
                                      f'Could not choose parcels: {ps}</div>')
            return
        t = ps.selection.get("t")
        when = "" if t is None else f" at {t / 60:g} min"
        if not len(ps):
            self.par_status.object = (f'<div class="cv-status">No parcels there{when}.</div>')
            return
        name = ps.name
        while name in self.psets:
            name += "′"
        ps.name = name
        color = color or SET_COLORS[(len(self.psets)) % len(SET_COLORS)]
        values = dict(color=color, visible=True, width=self.par_width.value,
                      alpha=self.par_alpha.value, heads=self.par_heads.value,
                      window=self.par_window.value, minutes=self.par_minutes.value,
                      after=self.par_after.value, render="lines")
        if style:
            values.update({k: style[k] for k in values if k in style})
            if values["render"] not in self.par_render.options.values():
                values["render"] = "lines"
        if not isinstance(layer_id, str) or not layer_id or any(
                e["id"] == layer_id for e in self.psets.values()):
            layer_id = uuid4().hex
        self.psets[name] = dict(set=ps, id=layer_id, **values)
        if defer:
            return
        capped = f" (of {ps.matched:,})" if ps.matched > len(ps) else ""
        self.par_status.object = (f'<div class="cv-status"><b>{escape(name)}'
                                  f'</b>: {len(ps):,} parcels{capped}{when}.</div>')
        self._par_list_options(name)
        self._par_redraw()
        self._update_items()
        self._par_added += 1  # (last: the set is listed and drawn)

    def _par_list_options(self, value=None):
        names = list(self.psets)
        self._par_sync = True
        try:
            self.par_list.options = names
            self.par_list.value = value if value in names else (names[-1] if names else None)
        finally:
            self._par_sync = False
        self._par_sync_controls()

    def _par_sync_controls(self):
        if self.analysis:
            self.analysis.reset()
        e = self.psets.get(self.par_list.value)
        self._par_sync = True
        try:
            for w in (self.par_remove, self.par_save, self.par_rename, self.par_export,
                      self.par_duplicate, self.par_solo, self.par_list, self.par_refine,
                      self.par_within, *self._par_controls.values()):
                w.disabled = e is None
            self.par_rename.value = self.par_list.value or ""
            self.par_solo.value = bool(e and e["id"] == self._par_solo)
            if e is None:
                self.par_within.value = False
                self.par_exp_box.visible = False
                self.par_status.object = ""
                return
            for k, w in self._par_controls.items():
                w.value = e[k]
            if self._pexp_built:
                self._pexp_path_auto()
                self._pexp_update()
        finally:
            self._par_sync = False

    def _on_par_pick(self, ev):
        if not self._par_sync:
            self._par_sync_controls()
            self._par_redraw()

    def _on_par_rename(self, ev):
        old, new = self.par_list.value, (ev.new or "").strip()
        if self._par_sync or not old:
            return
        if new == old:
            self.par_rename.value = old
            return
        if not new or new in self.psets:
            self._par_sync_controls()
            self.par_status.object = "Choose a unique, non-empty name."
            return
        self.psets = OrderedDict((new if k == old else k, v) for k, v in self.psets.items())
        self.psets[new]["set"].name = new
        self.par_status.object = ""
        self._par_list_options(new)
        self._par_key = None
        self._par_redraw()
        self._update_items()

    def _par_drop(self, name):
        if name in self.psets:
            active = self.par_list.value
            layer = self.psets.pop(name)["id"]
            self.inspector.drop(layer)
            if layer == self._par_solo:
                self._par_solo = None
            self.par_status.object = ""
            self._par_list_options(active)
            self._par_redraw()
            self._update_items()

    def _par_clear(self):
        self.gen["par"] += 1
        self._par_solo = None
        self._par_thinned.clear()
        self.psets.clear()
        if self.inspector:
            self.playback.reset(redraw=False)
            self.inspector.drop()
        self._par_list_options()
        self._par_redraw()
        self._update_items()

    # ------------------------------------------------------------------ files
    def _par_saved_options(self):
        if self.pf is None:
            return
        self.inspector.bind_run()
        opts = {os.path.basename(p)[:-4]: p for p in P.list_sets(self.run.path)}
        self.par_saved.options = opts
        self.par_load.disabled = not opts
        self._par_setup_load()

    def _par_setup_load(self):
        """Fill the Setup tab (when shown) for this run's parcel file: in the "par" pool
        (the first parcel positions and the run's log are read)."""
        tabs = getattr(self, "par_tabs", None)
        pf, run = self.pf, self.run
        if tabs is None or pf is None or tabs.active != len(tabs) - 1 \
                or self._par_setup_key == (run.path, pf.sig):
            return
        self._par_setup_key = key = (run.path, pf.sig)
        self.par_setup.object = '<div class="cv-hint">Reading the parcel setup…</div>'

        def job():
            try:
                text = parcel_setup.html(pf, parcel_setup.summary(pf, run))
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                text = (f'<div class="cv-status" style="color:#f87171">Could not read the '
                        f'parcel setup: {escape(str(e))}</div>')

            def apply():
                if self._par_setup_key == key:
                    self.par_setup.object = text
            self._schedule(apply)
        self.pools["par"].submit(job)

    def _on_par_save(self, ev):
        e = self.psets.get(self.par_list.value)
        if e is None:
            return
        path = P.set_path(self.run.path, e["set"].name)
        self.confirm.ask([path], partial(self._par_save, e["set"]))

    def _par_save(self, ps):
        try:
            path = P.save_set(self.run.path, ps)
        except OSError as e:
            self.par_status.object = (f'<div class="cv-status" style="color:#f87171">Could '
                                      f'not save: {e}</div>')
            return
        self.par_status.object = f'<div class="cv-status">Saved to <code>{path}</code></div>'
        self._par_saved_options()

    def _on_par_load(self, ev):
        path = self.par_saved.value
        if not path:
            return
        try:
            ps = P.ParcelSet.load(path)
        except (OSError, ValueError, KeyError) as e:
            self.par_status.object = (f'<div class="cv-status" style="color:#f87171">Could '
                                      f'not load: {e}</div>')
            return
        if ps.provenance.get("parcel_count", self.pf.n) != self.pf.n:
            self.par_status.object = "Parcel count differs from the saved run."
            return
        if len(ps.ids) and (ps.ids[0] < 0 or ps.ids[-1] >= self.pf.n):
            self.par_status.object = ('<div class="cv-status" style="color:#f87171">That set '
                                      'contains invalid parcel IDs for this run.</div>')
            return
        self._show_panel(True, "Parcels")
        self.gen["par"] += 1
        g, pf = self.gen["par"], self.pf

        def job():
            if g != self.gen["par"] or pf is not self.pf:
                return
            try:
                names = self._par_names()
                pf.trajectories(ps, names, self._par_progress(ps, names))
                res = ps
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                res = e
            self._schedule(partial(self._par_add, res, None, g))
        self.pools["par"].submit(job)

    # ------------------------------------------------------------------ drawing
    # ------------------------------------------------------------------ export
    def _on_par_export(self, ev):
        """Show (building it the first time) or hide the export row."""
        if not self._pexp_built:
            self._pexp_widgets()
        self.par_exp_box.visible = not self.par_exp_box.visible
        if self.par_exp_box.visible:
            self._pexp_path_auto()
            self._pexp_update()

    def _pexp_widgets(self):
        self._pexp_built = True
        pf = self.pf
        opts = {}
        for group in P.var_choices(pf).values():
            opts.update(group)
        self.pexp_vars = pn.widgets.MultiChoice(
            name="Variables (x, y, z always)", options=opts, width=520,
            value=[n for n in pf.vars if n not in P.EXPORT_SKIP + P.POS],
            search_option_limit=60,
            description="Variables of the parcel output, or 3D fields sampled at the "
                        "parcels (sampling reads each 3D output once)")
        self.pexp_fmt = pn.widgets.Select(
            name="Format", options={"netCDF (.nc)": ".nc", "CSV (.csv)": ".csv"},
            value=".nc", width=120,
            description="netCDF: (time, parcel) arrays, as CM1 writes them; CSV: one row "
                        "per parcel and time")
        self.pexp_times = pn.widgets.Select(
            name="Times", value="all", width=200,
            options={"All parcel times": "all", "Up to the shown time": "until",
                     "Last minutes (as the tails)": "last"})
        self.pexp_every = pn.widgets.IntInput(name="Every n-th", value=1, start=1, width=90)
        self.pexp_path = pn.widgets.TextInput(name="File", width=520)
        self.pexp_zip = pn.widgets.Checkbox(name="Compress (netCDF)", value=True,
                                            margin=(5, 10, 14, 10))
        self.pexp_sr = pn.widgets.Checkbox(
            name="Also x_sr, y_sr (as the tails are seen)", value=True,
            margin=(5, 10, 14, 10))  # (x, y in the tails' frame, equal to them now)
        self.pexp_go = pn.widgets.Button(name="Write", icon="file-export",
                                         button_type="primary", height=32, margin=(5, 4))
        self.pexp_stop = pn.widgets.Button(name="Stop", icon="player-stop",
                                           button_type="light", height=32, margin=(5, 4),
                                           disabled=True)
        self.pexp_note = _html()
        for w in (self.pexp_vars, self.pexp_times, self.pexp_every, self.pexp_sr):
            w.param.watch(lambda e: self._pexp_update(), "value")
        self.pexp_fmt.param.watch(lambda e: (self._pexp_path_auto(), self._pexp_update()),
                                  "value")
        self.pexp_go.on_click(self._on_pexp_go)
        self.pexp_stop.on_click(lambda e: self._pexp_cancel())
        self.par_exp_box.objects = [
            pn.FlexBox(self.pexp_vars, self.pexp_fmt, self.pexp_times, self.pexp_every,
                       self.pexp_path, self.pexp_zip, self.pexp_sr, self.pexp_go,
                       self.pexp_stop,
                       flex_wrap="wrap", align_items="flex-end", gap="0 4px",
                       sizing_mode="stretch_width"),
            self.pexp_note]

    def _pexp_path_auto(self):
        """The default file of the chosen set and format, unless one was typed."""
        e = self.psets.get(self.par_list.value)
        if e is None:
            return
        auto = P.export_path(self.run.path, e["set"], self.pexp_fmt.value)
        if not self.pexp_path.value or self.pexp_path.value == self._pexp_auto:
            self.pexp_path.value = auto
        self._pexp_auto = auto

    def _pexp_plan(self):
        """(set, variables, parcel time indices) of the export, or raises ValueError."""
        e = self.psets.get(self.par_list.value)
        if e is None:
            raise ValueError("no set chosen")
        mode = self.pexp_times.value
        sl = self.pf.window(float(self.run.times[self.t]), mode, self.par_minutes.value)
        ti = np.arange(sl.start, sl.stop, max(1, int(self.pexp_every.value or 1)))
        if not len(ti):
            raise ValueError("no parcel times up to the shown time")
        return e["set"], P.export_names(self.pf, self.pexp_vars.value), ti

    def _pexp_frame(self):
        """(shift, frame text) of the x_sr, y_sr columns, or (None, "")."""
        f = self.par_frame.value
        if f == "grid" or not self.pexp_sr.value:
            return None, ""
        ts = float(self.run.times[self.t])
        motion = (self.par_fu.value or 0.0, self.par_fv.value or 0.0)
        shift = P.frame_shift(self.pf, self.run, ts, f, motion, self.fixes)
        return (None, "") if shift is None else \
            (shift, f"{P.frame_label(f, motion)}, the same as x, y at {ts:g} s")

    def _pexp_update(self):
        if self._pexp_built:
            self.pexp_sr.visible = self.par_frame.value != "grid"
        if not self.pexp_go.disabled:  # (not while one is being written)
            try:
                ps, names, ti = self._pexp_plan()
            except ValueError as e:
                self._pexp_msg(str(e), error=True)
                return
            fmt = "CSV" if self.pexp_fmt.value == ".csv" else "netCDF"
            sr = self._pexp_frame()[0] is not None
            self._pexp_msg(f"{ps.name}: {len(ps):,} parcels × {len(ti)} parcel times × "
                           f"{len(names) + 2 * sr} variables, about "
                           f"{ex.size_text(P.export_bytes(ps, names + ["x"] * 2 * sr, len(ti), fmt))}"
                           + (" before compression" if fmt == "netCDF" else ""))

    def _pexp_msg(self, msg, error=False):
        style = ' style="color:#f87171"' if error else ""
        self.pexp_note.object = f'<div class="cv-status"{style}>{msg}</div>'

    def _on_pexp_go(self, ev):
        try:
            ps, names, ti = self._pexp_plan()
            path = config.expand(self.pexp_path.value.strip()) or \
                P.export_path(self.run.path, ps, self.pexp_fmt.value)
            if not path.endswith(tuple(P.EXPORT_FORMATS)):
                path += self.pexp_fmt.value
            P.export_format(path)
        except ValueError as e:
            self._pexp_msg(str(e), error=True)
            return
        self.confirm.ask([path], partial(self._pexp_start, ps, names, ti, path))

    def _pexp_start(self, ps, names, ti, path):
        self.gen["pexp"] += 1
        g = self.gen["pexp"]
        self.pexp_go.disabled, self.pexp_stop.disabled = True, False
        self._pexp_msg(f'<span class="busy">● Writing {ps.name}…</span>')
        self.pools["pexp"].submit(self._pexp_job, g, ps, names, ti, path,
                                  self.pexp_zip.value, *self._pexp_frame())

    def _pexp_job(self, g, ps, names, ti, path, compress, shift=None, frame=""):
        t0, last = _time.time(), [0.0]

        def progress(done, total, what):
            if _time.time() - last[0] >= 1.0 or done == total:
                last[0] = _time.time()
                self._schedule(partial(self._pexp_progress, g, f"{done}/{total} · {what}"
                                       f" · {_time.time() - t0:.0f} s"))
        sampling = self._par_progress(ps, names)
        try:
            if sampling is not None:  # (3D fields at the parcels: sampled first)
                self.pf.trajectories(ps, names, sampling)
            r = P.export_set(self.pf, ps, path, names, ti, compress, progress,
                             lambda: g != self.gen["pexp"], shift, frame)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._schedule(partial(self._pexp_finish, f"Export error: {e}", True))
            return
        msg = ("Stopped: nothing written." if r["cancelled"] else
               f"Saved <code>{r['path']}</code> · {r['parcels']:,} parcels × {r['times']} "
               f"times · {_time.time() - t0:.0f} s")
        self._schedule(partial(self._pexp_finish, msg, False))

    def _pexp_progress(self, g, what):
        if g == self.gen["pexp"]:
            self._pexp_msg(f'<span class="busy">● Writing… {what}</span>')

    def _pexp_finish(self, msg, error):
        self.par_status.object = ""
        self._pexp_msg(msg, error)
        self.pexp_go.disabled, self.pexp_stop.disabled = False, True

    def _pexp_cancel(self):
        self.gen["pexp"] += 1  # (the job stops after the variable it is on)
        self.pexp_stop.disabled = True
        self._pexp_msg('<span class="busy">● Stopping…</span>')

    def _par_redraw(self):
        """Trajectories (when what they show changed) and heads at the shown time."""
        if self.pf is None:
            return
        cvar = self.par_color.value
        names = self._par_names()
        active = self.psets.get(self.par_list.value)
        visible = [(n, e) for n, e in self.psets.items() if self._par_shown(e)]
        needed = {e["set"].key: e["set"] for _, e in visible}
        budget = active and self.par_plot_kind.value == "budget"
        if budget:
            needed[active["set"].key] = active["set"]
        pf, run = self.pf, self.run
        missing = [ps for ps in needed.values() if not pf.ready(ps, names)]
        if missing:  # read first (in the pool: from the cache or the files), then redraw
            request = (self.gen["par"], names, tuple(needed))
            if self._par_busy == request:
                return
            self._par_busy = request

            def current():
                return (pf is self.pf and request == self._par_busy
                        and request[0] == self.gen["par"])

            def done(error=None):
                if current():
                    self._par_busy = None
                    if error is not None:
                        self._par_failed(error)
                    else:
                        self.par_status.object = ""
                        self._par_redraw()

            def job():
                try:
                    for ps in missing:
                        if not current():
                            return
                        pf.trajectories(ps, names, self._par_progress(ps, names))
                except Exception as exc:  # noqa: BLE001
                    traceback.print_exc()
                    self._schedule(partial(done, exc))
                    return
                self._schedule(done)
            self.pools["par"].submit(job)
            return
        self._par_busy = None
        ts = float(run.times[self.t])
        per = P.period(run)
        trajs = [(n, e, pf.trajectories(e["set"], names)) for n, e in visible]
        indices = self._par_indices(trajs, ts, "map")
        seen = [(name, e, self._par_moving(tr, ts)) for name, e, tr in trajs]
        vals = [tr[cvar] for _, _, tr in trajs] if cvar else []
        if vals:
            lo, hi = P.value_range(vals)
            self.par_mapper.update(palette=palette(self.par_cmap.value), low=lo, high=hi)
        color = transform("val", self.par_mapper) if cvar else "color"
        for r in (self.par_seg, self.par_xs_seg):
            r.glyph.line_color = color
        self.par_head.glyph.fill_color = self.par_xs_head.glyph.fill_color = color
        frame = self._par_frame_key()
        key = (self._par_look_key(), tuple((i[0], i[-1], len(i)) if len(i) else ()
                                           for i in indices.values()),
               ts if frame[0] != "grid" else None)
        if key != self._par_key:
            self._par_key = key
            self.par_seg_src.data = _segments(seen, indices, cvar, per)
        heads = dict(EMPTY_HEAD)
        if trajs:
            parts = []
            for name, e, tr in seen:
                if not e["heads"]:
                    continue
                x, y, z = P.heads(pf, tr, ts, self.par_interp.value, per)
                v = P.at_time(pf, tr[cvar], ts, self.par_interp.value) if cvar else z
                ok = np.isfinite(x) & np.isfinite(y)
                parts.append(dict(x=x[ok], y=y[ok], z=z[ok], val=v[ok],
                                  alpha=np.full(ok.sum(), e["alpha"]),
                                  color=np.full(ok.sum(), e["color"]),
                                  pid=e["set"].ids[ok], set=np.full(ok.sum(), name)))
            if parts:
                heads = {k: np.concatenate([p[k] for p in parts]) for k in EMPTY_HEAD}
        self.par_head_src.data = heads
        if vals:  # (the bar after the values it is for: never the old ones beside it)
            self.par_cbar.title = pf.title(cvar) if P.grid_field(cvar) else \
                f"parcel {pf.title(cvar)}"
        self.par_cbar.visible = bool(vals)
        self._par_xs(trajs)
        self._par_3d(trajs)
        self.inspector.draw(trajs, ts)
        if self.playback.timer is not None and self.playback.mode.value == "Evolving":
            self.playback.wait_for_paint()
        if budget:
            trajs = [(self.par_list.value, active, pf.trajectories(active["set"], names))]
        self._par_plot(trajs, ts)
        self._par_summary(active, visible)
        self._par_note()

    def _par_summary(self, active, visible):
        summary = f"{len(visible)} of {len(self.psets)} sets shown"
        if active:
            ps = active["set"]
            summary += f" · {len(ps):,} parcels in active set"
            summary += f" · {ps.matched:,} matched before cap"
            if ps.selection.get("t") is not None:
                summary += f' · selected at {ps.selection["t"] / 60:g} min'
            if active["window"] in ("backward", "forward", "around"):
                sl = self._par_window(active, float(self.run.times[self.t]))
                times = self.pf.times[sl]
                if len(times):
                    summary += f" · fixed tails {times[0] / 60:g}–{times[-1] / 60:g} min"
        if self._par_solo and visible:
            summary += " · Solo " + escape(visible[0][0])
        if (self.par_plot_kind.value == "time" and self.par_plot_each.value
                and any(len(e["set"]) > MAX_PLOT_LINES for _, e in visible)):
            summary += f" · Showing up to {MAX_PLOT_LINES} individual histories per set"
        thinned = [view for view, thin in self._par_thinned.items() if thin]
        if thinned:
            summary += " · Thinned tails on " + ", ".join(thinned)
        self.par_population.object = summary

    def _par_note(self):
        """The time note under the panel: which parcel time the heads are at."""
        if self.pf is None:
            return
        if not self.psets:
            self.par_info.object = self._par_info()
            return
        ts = float(self.run.times[self.t])
        b = self.pf.bracket(ts)
        if b is None:
            txt = "no parcel output at the shown time"
        elif b[0] == b[1]:
            txt = f"heads at parcel time {self.pf.times[b[0]] / 60:g} min"
        elif self.par_interp.value:
            txt = (f"heads between parcel times {self.pf.times[b[0]] / 60:g} and "
                   f"{self.pf.times[b[1]] / 60:g} min")
        else:
            txt = f"heads at parcel time {self.pf.times[b[0]] / 60:g} min (the one before)"
        f = self.par_frame.value
        if f == "track" and len(self.fixes) < 2:
            txt += "; no track of two fixes or more yet, so tails as on the grid"
        elif f != "grid":
            txt += "; tails " + P.frame_label(f, (self.par_fu.value or 0.0,
                                                  self.par_fv.value or 0.0))
        self.par_info.object = self._par_info(f" Now: {txt}.")

    # ------------------------------------------------------------------ cross-section
    def _par_look_key(self):
        """What every drawing of the trajectories depends on besides the time."""
        return (tuple((n, e["id"], e["set"].key, e["set"].selection.get("t"),
                       *(e[k] for k in self._par_controls if k != "render"))
                      for n, e in self.psets.items() if self._par_shown(e)),
                self.par_color.value, self.par_cmap.value, self.par_interp.value,
                self._par_frame_key())

    def _par_window(self, e, t):
        return self.pf.window(t, e["window"], e["minutes"],
                              anchor=e["set"].selection.get("t"), after=e["after"])

    def _par_indices(self, trajs, t, view):
        """Divide the view budget proportionally to each layer's unthinned work."""
        budget = MAX_3D_POINTS if view == "3D" else MAX_SEGMENTS
        windows = {}
        for _, e, _ in trajs:
            if view == "3D" and e["render"] == "particles":
                continue
            sl = self._par_window(e, t)
            windows[e["id"]] = (sl, len(e["set"]))
        indices, thin = _display_indices(windows, budget)
        self._par_thinned[view] = thin
        return indices

    def _par_xs(self, trajs):
        """The parcels within ± the distance of the section's line, projected onto it,
        at the section's time: heads, and the parts of their tails near it (or whole)."""
        t = self._par_xs_t
        if len(self.xs_pts) != 2 or t is None or not trajs:
            self._par_thinned.pop("section", None)
            if self._par_xs_key is not None:
                self._par_xs_key = None
                self.par_xs_src.data, self.par_xs_head_src.data = dict(EMPTY_SEG), \
                    dict(EMPTY_HEAD)
            return
        A, B = self.xs_pts
        w = float(self.par_xs_within.value or 0.0)
        key = (self._par_look_key(), tuple(self.xs_pts), t, w, self.par_xs_tails.value)
        if key == self._par_xs_key:
            return
        self._par_xs_key = key
        pf, per, cvar = self.pf, P.period(self.run), self.par_color.value
        L = float(np.hypot(B[0] - A[0], B[1] - A[1]))
        indices = self._par_indices(trajs, t, "section")
        whole = self.par_xs_tails.value == "whole"

        def inside(s, d):
            return np.isfinite(s) & (np.abs(d) <= w) & (s >= 0.0) & (s <= L)

        segs, hds = {k: [] for k in EMPTY_SEG}, []
        for name, e, tr in trajs:
            idx = indices[e["id"]]
            tr = self._par_moving(tr, t)
            hx, hy, hz = P.heads(pf, tr, t, self.par_interp.value, per)
            hs, hd = P.section_xy(hx, hy, A, B)
            near = inside(hs, hd)
            if e["heads"]:
                v = P.at_time(pf, tr[cvar], t, self.par_interp.value) if cvar else hz
                hds.append(dict(x=hs[near], y=hz[near], z=hz[near], val=v[near],
                                alpha=np.full(near.sum(), e["alpha"]),
                                color=np.full(int(near.sum()), e["color"]),
                                pid=e["set"].ids[near], set=np.full(int(near.sum()), name)))
            if len(idx) < 2:
                continue
            x, y, z = tr["x"][idx], tr["y"][idx], tr["z"][idx]
            S, D = P.section_xy(x, y, A, B)
            ok = P.joined(x, y, per) & np.isfinite(z[:-1]) & np.isfinite(z[1:])
            if whole:
                ok &= near[None, :]
            else:
                into = inside(S, D)
                ok &= into[:-1] & into[1:]
            v = tr[cvar][idx] if cvar else z
            for k, a in (("x0", S[:-1]), ("x1", S[1:]), ("y0", z[:-1]), ("y1", z[1:]),
                         ("val", 0.5 * (v[:-1] + v[1:]))):
                segs[k].append(a[ok])
            _segment_style(segs, e, ok.sum())
        self.par_xs_src.data = ({k: np.concatenate(v) for k, v in segs.items()}
                                if segs["x0"] else dict(EMPTY_SEG))
        self.par_xs_head_src.data = ({k: np.concatenate([h[k] for h in hds])
                                      for k in EMPTY_HEAD} if hds else dict(EMPTY_HEAD))

    # ------------------------------------------------------------------ 3D view
    def _par_3d_traces(self, fig):
        """Empty parcel traces in a new 3D scene (filled by _par_3d, then restyled)."""
        if self.pf is None:
            return
        if hasattr(self, "par_volume") and self._s3 is not None:
            self.par_volume.attach(fig)
        # Reserve spare slots so ordinary edits only restyle existing traces.
        # Only a scene accepted by the viewer generation guard releases playback.
        if self.playback.pending == self.gen["3d"]:
            self.playback.pending = None
        self.inspector.attach()
        self._par_pairs = []
        self._par_effects = []
        self._par_grow_traces(fig, max(4, len(self.psets)))
        self._par_3d_key = None

    def _par_grow_traces(self, fig, count):
        import plotly.graph_objects as go
        traces = []
        for i in range(len(self._par_pairs), count):
            suffix = str(i) if i else ""
            traces.extend([
                go.Scatter3d(x=[], y=[], z=[], mode="lines", meta="parcels" + suffix,
                             connectgaps=False, hoverinfo="name", showlegend=False),
                go.Scatter3d(x=[], y=[], z=[], mode="markers", meta="parcelheads" + suffix,
                             marker=dict(size=3, line=dict(color=BG, width=0.5)),
                             hovertemplate="%{fullData.name} #%{text}<br>z %{z:.2f} km<extra></extra>",
                             showlegend=False)])
        if traces:
            fig.add_traces(traces)
            added = fig.data[-len(traces):]
            self._par_pairs.extend(zip(added[::2], added[1::2]))
            # Two more opacity bands and a mesh slot per layer. Reserve them
            # up front so changing modes never needs to rebuild the scene.
            effects = []
            for i in range(len(self._par_effects), count):
                effects.extend(go.Scatter3d(x=[], y=[], z=[], mode="lines",
                                            meta=f"parcelband{i}-{j}", connectgaps=False,
                                            hoverinfo="name", showlegend=False)
                               for j in range(2))
                effects.append(go.Mesh3d(x=[], y=[], z=[], i=[], j=[], k=[],
                                         meta=f"parcelmesh{i}", hoverinfo="name",
                                         showlegend=False, showscale=False))
            fig.add_traces(effects)
            added = fig.data[-len(effects):]
            self._par_effects.extend(zip(added[::3], added[1::3], added[2::3]))

    def _par_3d(self, trajs):
        """Use the rendered grid as the frame reference even during playback."""
        if hasattr(self, "par_volume"):
            self.par_volume.invalidate()
        s3 = self._s3
        if s3 is None:
            if hasattr(self, "par_drawer"):
                self.par_drawer.title = "Parcels"
            self.par_scene_info.object = "Render a scene to see parcel counts and time."
            return
        if self._fig3d is None or not getattr(self, "_par_pairs", None):
            return
        if not self.par_3d.value:
            trajs = []
        reference = float(self.run.times[s3["t"]])
        t = self.playback.scene_time(reference)
        self.playback.track(trajs, reference, t)
        key = (self._par_look_key(), self.playback.time, self.playback.mode.value,
               s3["t"], s3.get("box"), s3.get("ztop"),
               tuple(e["render"] for _, e, _ in trajs),
               self.par_mapper.low, self.par_mapper.high)
        if key == self._par_3d_key:
            return
        self.inspector.picks.clear()
        self._par_grow_traces(self._fig3d, len(trajs))
        for lines, hd in self._par_pairs[len(trajs):]:
            if lines.legendgroup:
                lines.update(x=[], y=[], z=[], name="", legendgroup="", customdata=[],
                             line=dict(color=[], showscale=False))
                hd.update(x=[], y=[], z=[], name="", legendgroup="", customdata=[],
                          marker=dict(color=[], showscale=False))
        pf, run, per, cvar = self.pf, self.run, P.period(self.run), self.par_color.value
        box, top = s3["box"], float(s3["ztop"])
        stamp = f"Scene {reference / 60:g} min"
        if self.playback.time is not None:
            stamp += f" · {self.playback.mode.value} · Parcels {t / 60:g} min"
        if hasattr(self, "par_drawer"):
            self.par_drawer.title = f"Parcels · {stamp}"
        sets = "set" if len(trajs) == 1 else "sets"
        notes = [f"<b>{stamp}</b> · {len(trajs)} {sets} shown"]
        if not self.par_3d.value:
            notes[0] += " · 3D parcels off"
        indices = self._par_indices(trajs, t, "3D")
        if self._par_thinned["3D"]:
            notes.append("Thinned tails")
        # Bound the total mesh payload, even with many small sets.
        work = sum(max(0, len(indices[e["id"]]) - 1) * len(e["set"])
                   for _, e, _ in trajs if e["render"] in ("arrows", "tubes"))
        preview = work <= MAX_PREVIEW_SEGMENTS
        if not preview:
            notes.append(f"{work:,} preview segments · using lines")
        for i, effects in enumerate(self._par_effects):
            mode = trajs[i][1]["render"] if i < len(trajs) else None
            for trace in effects[:2]:
                if mode != "fade" and trace.legendgroup:
                    trace.update(x=[], y=[], z=[], legendgroup="", customdata=[], line_showscale=False)
            mesh = effects[2]
            if mesh.legendgroup and (not preview or mode not in ("arrows", "tubes")):
                mesh.update(x=[], y=[], z=[], i=[], j=[], k=[], legendgroup="", customdata=[], showscale=False)
        if not trajs:
            self.par_scene_info.object = notes[0]
            self._par_3d_key = key
            return
        scale = dict(colorscale=floor_colorscale(self.par_cmap.value),
                     cmin=self.par_mapper.low, cmax=self.par_mapper.high) if cvar else {}
        bar = dict(title=dict(text=self.par_cbar.title, font=dict(color=MUTED, size=11)),
                   thickness=12, len=0.5, x=0.0, xanchor="left", y=0.5,
                   tickfont=dict(color=MUTED, size=10), outlinewidth=0)

        if cvar:
            gradient = ",".join(f"{c} {f:.2%}" for f, c in scale["colorscale"])
            notes.append(f"{escape(self.par_cbar.title)} · {self.par_mapper.low:g} "
                         f'<span style="display:inline-block;width:90px;height:10px;'
                         f'background:linear-gradient(to right,{gradient})"></span> '
                         f"{self.par_mapper.high:g}")
        legend = bool(cvar)
        for (name, e, tr), (lines, hd), (mid, late, mesh) in zip(
                trajs, self._par_pairs, self._par_effects):
            mode = e["render"]
            tr = self._par_moving(tr, reference)
            bands, count = scene.paths(tr, indices.get(e["id"], ()), box, top, per,
                                       cvar, mode == "fade", e["set"].ids)
            common = dict(name=name, legendgroup=e["id"])
            width = e["width"] or 1
            if preview and mode in ("arrows", "tubes"):
                data = scene.mesh(bands[0], width, mode == "arrows") if count else {}
                if data:
                    self.inspector.register(mesh, data)
                show = legend and bool(data)
                mesh.update(**(data or dict(x=[], y=[], z=[], i=[], j=[], k=[])),
                            **common, opacity=e["alpha"], color=None if cvar else e["color"],
                            showscale=show, colorbar=bar, **scale)
                if not cvar:
                    mesh.intensity = None
                legend = legend and not show
                if mode == "tubes" and data:
                    bands = []
            traces = (lines, mid, late) if mode == "fade" else (lines,)
            for j, trace in enumerate(traces):
                path = bands[j] if j < len(bands) else None
                show = legend and bool(path)
                coords = path or dict(x=[], y=[], z=[])
                if path:
                    self.inspector.register(trace, coords)
                color = np.nan_to_num(coords.pop("c")) if path and cvar else e["color"]
                alpha = e["alpha"] * ((j + 1) / len(bands) if path else 1)
                trace.update(**coords, **common, opacity=alpha,
                             line=dict(color=color, width=2 * width,
                                       showscale=show, colorbar=bar, **scale))
                legend = legend and not show
            hc = e["color"]
            points = dict(x=[], y=[], z=[], customdata=[])
            if e["heads"] or mode == "particles":
                hx, hy, hz = P.heads(pf, tr, t, self.par_interp.value, per)
                ok = scene.inside(hx, hy, hz, box, top)
                if cvar:
                    v = _value_at(pf, tr, cvar, t, self.par_interp.value, per)
                    ok &= np.isfinite(v)
                    hc = v[ok]
                points = dict(x=hx[ok], y=hy[ok], z=hz[ok],
                              text=e["set"].ids[ok], pid=e["set"].ids[ok])
                self.inspector.register(hd, points)
            show = legend and bool(len(points["x"]))
            hd.update(**points, **common, opacity=e["alpha"],
                      marker=dict(color=hc, showscale=show,
                                  colorbar=bar, **scale))
            legend = legend and not show
            swatch = "" if cvar else f'<span style="color:{escape(e["color"])}">●</span> '
            notes.append(f'{swatch}{escape(name)} · {count:,} paths · {len(points["x"]):,} heads')
        self.par_scene_info.object = "<br>".join(notes)
        self._par_3d_key = key

    # ------------------------------------------------------------------ the plot
    def _par_plot(self, trajs, ts):
        """A variable over the parcel times (each parcel, centre, band) per set, or two
        variables against each other at the shown time."""
        pf, fig = self.pf, self.pp_fig
        self.par_plot.visible = bool(trajs)
        kind, yv = self.par_plot_kind.value, self.par_plot_y.value
        self.pp_now.location = ts / 60.0
        self.pp_now.visible = kind == "time"
        budget = kind == "budget"
        self.pp_fig.legend[0].visible = budget and bool(trajs)
        if not budget or not trajs:
            for src in self.pp_bud.values():
                src.data = dict(x=[], y=[])
        if not trajs or not (yv or budget):
            self._pp_key = None
            for src in (self.pp_band, self.pp_each, self.pp_mid, self.pp_scat):
                src.data = {k: [] for k in src.data}
            return
        if budget:
            self._par_budget(trajs)
            return

        label = pf.title
        fig.yaxis.axis_label = label(yv)
        if kind == "scatter":
            self._pp_key = None
            xv, per = self.par_plot_x.value, P.period(self.run)
            fig.xaxis.axis_label = label(xv)
            parts = []
            for name, e, tr in trajs:
                a = _value_at(pf, tr, xv, ts, self.par_interp.value, per)
                b = _value_at(pf, tr, yv, ts, self.par_interp.value, per)
                ok = np.isfinite(a) & np.isfinite(b)
                parts.append(dict(x=a[ok], y=b[ok], color=np.full(int(ok.sum()), e["color"]),
                                  pid=e["set"].ids[ok], set=np.full(int(ok.sum()), name)))
            self.pp_scat.data = {k: np.concatenate([p[k] for p in parts])
                                 for k in self.pp_scat.data}
            for src in (self.pp_band, self.pp_each, self.pp_mid):
                src.data = {k: [] for k in src.data}
            return
        key = (tuple((n, e["set"].key, e["color"]) for n, e, _ in trajs), yv,
               self.par_plot_each.value, self.par_plot_mid.value, self.par_plot_band.value)
        if key == self._pp_key:
            return
        self._pp_key = key
        fig.xaxis.axis_label = "time (min)"
        tm = pf.times / 60.0
        each = dict(xs=[], ys=[], color=[])
        mid = dict(xs=[], ys=[], color=[], name=[])
        band = dict(xs=[], ys=[], color=[])
        how, centre = self.par_plot_band.value, self.par_plot_mid.value
        for name, e, tr in trajs:
            a = tr[yv]
            if self.par_plot_each.value:
                cols = range(0, a.shape[1], max(1, int(np.ceil(a.shape[1] / MAX_PLOT_LINES))))
                each["xs"] += [tm] * len(cols)
                each["ys"] += [a[:, j] for j in cols]
                each["color"] += [e["color"]] * len(cols)
            if not (how or centre) or a.shape[1] < 2:
                continue
            c, lo, hi = ser.band(a.T, how or "minmax", centre)
            if centre:
                mid["xs"].append(tm)
                mid["ys"].append(c)
                mid["color"].append(e["color"])
                mid["name"].append(f"{name}: {centre}")
            if how:
                for xs, ys in _band_polys(tm, lo, hi):
                    band["xs"].append(xs)
                    band["ys"].append(ys)
                    band["color"].append(e["color"])
        self.pp_each.data, self.pp_mid.data, self.pp_band.data = each, mid, band
        self.pp_scat.data = {k: [] for k in self.pp_scat.data}

    def _par_budget(self, trajs):
        """The w budget of the set picked in Sets (else the last): the centre of each
        term over its parcels, a band if chosen; integrated: Δw and the time integrals
        of b, vpg and the rest since the set was chosen."""
        pf, fig = self.pf, self.pp_fig
        name = self.par_list.value if self.par_list.value in self.psets else trajs[-1][0]
        e, tr = next((e, tr) for n, e, tr in trajs if n == name)
        how, centre = self.par_plot_band.value, self.par_plot_mid.value or "mean"
        integ = self.par_plot_int.value
        key = ("budget", name, e["set"].key, how, centre, integ)
        if key == self._pp_key:
            return
        self._pp_key = key
        fig.xaxis.axis_label = "time (min)"
        u = pf.units("dwdt")
        fig.yaxis.axis_label = (f"{name}: w budget, integrated ({pf.units('w')})" if integ
                                else f"{name}: w budget ({u})")
        tm = pf.times / 60.0
        i0 = P.ref_index(pf, e["set"].selection)
        band = dict(xs=[], ys=[], color=[])
        for term, src in self.pp_bud.items():
            a = tr["w"] if integ and term == "dwdt" else tr[term]
            if integ:
                a = P.since(pf.times, a, i0, "delta" if term == "dwdt" else "int")
            c, lo, hi = ser.band(np.asarray(a, dtype=np.float64).T, how or "minmax", centre)
            src.data = dict(x=tm, y=c)
            lab = P.var_label(term)
            if integ:
                lab = "Δw" if term == "dwdt" else f"∫ ({lab}) dt" if " " in lab \
                    else f"∫ {lab} dt"
            self.pp_bud_items[term].label = lab
            if how and a.shape[1] > 1:
                for xs, ys in _band_polys(tm, lo, hi):
                    band["xs"].append(xs)
                    band["ys"].append(ys)
                    band["color"].append(BUDGET_COLORS[term])
        self.pp_band.data = band
        for src in (self.pp_each, self.pp_mid, self.pp_scat):
            src.data = {k: [] for k in src.data}

    # ------------------------------------------------------------------ session
    def _par_state(self):
        active = self.psets.get(self.par_list.value, {})
        return dict(active=active.get("id"), solo=self._par_solo,
                    inspection=self.inspector.state() if self.inspector else None,
                    parcel_count=self.pf.n if self.pf is not None else None,
                    sets=[dict(name=n, id=e["id"], **{k: e[k] for k in self._par_controls},
                               rule=e["set"].rule, provenance=e["set"].provenance,
                               matched=e["set"].matched,
                               ids=None if e["set"].rule else e["set"].ids.tolist())
                          for n, e in self.psets.items()],
                    look=dict(color=self.par_color.value, cmap=self.par_cmap.value,
                              window=self.par_window.value, minutes=self.par_minutes.value,
                              heads=self.par_heads.value, interp=self.par_interp.value,
                              frame=self.par_frame.value, frame_u=self.par_fu.value,
                              frame_v=self.par_fv.value, width=self.par_width.value, alpha=self.par_alpha.value,
                              xs_within=self.par_xs_within.value,
                              xs_tails=self.par_xs_tails.value, in3d=self.par_3d.value,
                              plot=self.par_plot_kind.value, plot_y=self.par_plot_y.value,
                              plot_x=self.par_plot_x.value, each=self.par_plot_each.value,
                              mid=self.par_plot_mid.value, band=self.par_plot_band.value,
                              plot_int=self.par_plot_int.value))

    def _put_parcels(self, pr, put):
        if pr is None or self.pf is None:
            return
        self._par_clear()
        look = pr.get("look", {})
        for k, w in (("color", self.par_color), ("cmap", self.par_cmap),
                     ("window", self.par_window), ("minutes", self.par_minutes),
                     ("heads", self.par_heads), ("interp", self.par_interp),
                     ("frame_u", self.par_fu), ("frame_v", self.par_fv),
                     ("frame", self.par_frame), ("width", self.par_width), ("alpha", self.par_alpha),
                     ("xs_within", self.par_xs_within), ("xs_tails", self.par_xs_tails),
                     ("in3d", self.par_3d), ("plot", self.par_plot_kind),
                     ("plot_y", self.par_plot_y), ("plot_x", self.par_plot_x),
                     ("each", self.par_plot_each), ("mid", self.par_plot_mid),
                     ("band", self.par_plot_band), ("plot_int", self.par_plot_int)):
            put(w, look.get(k), f"parcel {k}")
        items = pr.get("sets") or []
        if not items:
            return
        g, pf = self.gen["par"], self.pf

        def job():
            out, errors = [], []
            for it in items:
                if g != self.gen["par"] or pf is not self.pf:
                    return
                try:
                    if it.get("rule"):
                        ps = P.select(pf, it["rule"], it["name"])
                    else:
                        if pr.get("parcel_count", pf.n) != pf.n:
                            raise ValueError("parcel count differs from the saved run")
                        ids = it.get("ids") or []
                        if any(type(i) is not int or not 0 <= i < pf.n for i in ids):
                            raise ValueError("invalid parcel IDs for this run")
                        ps = P.ParcelSet(ids, it["name"], matched=it.get("matched"),
                                         provenance=it.get("provenance"))
                    if not len(ps):
                        raise ValueError("no matching parcels")
                    names = self._par_names()
                    pf.trajectories(ps, names, self._par_progress(ps, names))
                    out.append((ps, it))
                except Exception as exc:  # restore other sets independently
                    errors.append(f"{it.get('name')}: {exc}")

            def apply():
                if g != self.gen["par"] or pf is not self.pf:
                    return
                for ps, it in out:
                    self._par_add(ps, style=it, layer_id=it.get("id"), defer=True)
                by_id = {e["id"]: n for n, e in self.psets.items()}
                self.inspector.restore(pr.get("inspection"), errors)
                if pr.get("solo") in by_id:
                    self._par_solo = pr["solo"]
                self._par_list_options(by_id.get(pr.get("active")))
                self._par_redraw()
                self._update_items()
                self.par_status.object = escape(" · ".join(errors))
                self._par_added += len(out)
            self._schedule(apply)
        self.pools["par"].submit(job)


def _value_at(pf, tr, name, t, interp, per):
    """Variable `name` of trajectories tr at model time t (x, y: wrap-aware)."""
    axis = {"x": 0, "y": 1}.get(name)
    return P.at_time(pf, tr[name], t, interp, (per or (None, None))[axis]
                     if axis is not None else None)


def _band_polys(t, lo, hi):
    """[(xs, ys)] polygons of a band lo..hi over t, one per stretch where it is there."""
    ok = np.isfinite(lo) & np.isfinite(hi)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], ok.astype(np.int8), [0]])))
    return [(np.concatenate([t[a:b], t[a:b][::-1]]), np.concatenate([hi[a:b], lo[a:b][::-1]]))
            for a, b in zip(edges[::2], edges[1::2]) if b - a > 1]


def _display_indices(windows, budget):
    work = {k: max(0, sl.stop - sl.start - 1) * n for k, (sl, n) in windows.items()}
    total = max(1, sum(work.values()))
    idx = {k: P.thin_times(sl, n, max(1, budget * work[k] / total))
           for k, (sl, n) in windows.items()}
    return idx, any(len(idx[k]) < sl.stop - sl.start for k, (sl, _) in windows.items())


def _segment_style(data, layer, count):
    data["color"].append(np.full(count, layer["color"]))
    for k in ("alpha", "width"):
        data[k].append(np.full(count, layer[k] or 1.0, dtype=np.float32))


def _segments(trajs, indices, cvar, per):
    """Segment glyph data for the displayed parcel times: no segment across a
    gap (NaN) or a wrap across a periodic boundary; at most MAX_SEGMENTS (every n-th
    parcel time beyond that)."""
    out = {k: [] for k in EMPTY_SEG}
    for name, e, tr in trajs:
        idx = indices[e["id"]]
        if len(idx) < 2:
            continue
        x, y = tr["x"][idx], tr["y"][idx]
        ok = P.joined(x, y, per)
        v = tr[cvar][idx] if cvar else tr["z"][idx]
        for k, a in (("x0", x[:-1]), ("x1", x[1:]), ("y0", y[:-1]), ("y1", y[1:]),
                     ("val", 0.5 * (v[:-1] + v[1:]))):
            out[k].append(a[ok])
        _segment_style(out, e, ok.sum())
    if not out["x0"]:
        return dict(EMPTY_SEG)
    return {k: np.concatenate(v) for k, v in out.items()}
