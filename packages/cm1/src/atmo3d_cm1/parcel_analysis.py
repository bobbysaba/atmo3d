"""On-demand diagnostics independent of the map, history and playback clocks."""
from html import escape
from io import BytesIO
import json
from zipfile import ZipFile, ZIP_DEFLATED

import panel as pn
from bokeh.palettes import Category10
from bokeh.plotting import figure

from atmo3d import public
from atmo3d.viewer.fieldmenu import FieldSelect
from atmo3d.viewer.numinput import FloatInput
from atmo3d.viewer.ui import style_fig
from . import parcel_events as E, parcels as P


class Analysis:
    result = None
    generation = 0

    def __init__(self, viewer):
        self.viewer = v = viewer
        choices = P.var_choices(v.pf)
        self.variable = FieldSelect(name="Plane or threshold", groups=choices,
                                    value="z", width=180)
        self.level = FloatInput(name="Level (variable units)", value=1., width=145)
        self.direction = pn.widgets.Select(name="Direction", options=["Rising", "Falling"],
                                           width=110)
        self.response = FieldSelect(name="Composite", groups=choices, width=180,
                                    value="w" if v.pf.has("w") else "z")
        self.step = FloatInput(name="Lag step (min)", value=1., start=.01, width=125)
        self.run = pn.widgets.Button(name="Analyze events", button_type="primary")
        self.keep = pn.widgets.Button(name="Keep crossers", disabled=True)
        self.download = pn.widgets.FileDownload(callback=self.archive, filename="events.zip",
                                                label="Download analysis", disabled=True)
        self.status = pn.pane.HTML("")
        self.output = pn.Column(sizing_mode="stretch_width")
        self.card = pn.Card(
            pn.pane.HTML("Active set · Full record in grid coordinates (km), independent of "
                         "display windows. Choose x, y or z for a plane. " + E.METHOD +
                         " Composite spans ±10 lag steps around first arrival. "
                         "The ZIP includes all rows and methods."),
            pn.FlexBox(self.variable, self.level, self.direction, self.response, self.step,
                       self.run, self.keep, self.download, align_items="flex-end"),
            self.status, self.output, title="Events and populations", collapsed=True,
            sizing_mode="stretch_width")
        for w in (self.variable, self.level, self.direction, self.response, self.step):
            w.param.watch(self.reset, "value")
        self.run.on_click(self.calculate)
        self.keep.on_click(self.subset)

    def reset(self, *_):
        self.generation += 1
        self.run.disabled = not self.viewer.psets or public.ACTIVE
        self.result = None
        self.output.clear()
        self.status.object = ""
        self.keep.disabled = self.download.disabled = True

    def calculate(self, _):
        self.reset()
        if self.run.disabled:
            return
        v = self.viewer
        pf, generation = v.pf, self.generation
        active = v.par_list.value
        groups = [(n, e["id"], e["set"]) for n, e in v.psets.items()]
        groups.sort(key=lambda g: g[0] != active)
        if self.level.value is None or not self.step.value or self.step.value <= 0:
            self.status.object = "Enter a level and a positive lag step."
            return
        args = (pf, groups, P.period(v.run) or (None, None), self.variable.value,
                self.level.value, self.direction.value, self.response.value, self.step.value * 60)
        self.status.object = "Analyzing full trajectories…"

        def finish(job):
            if generation != self.generation or pf is not v.pf or v.analysis is not self:
                return
            try:
                self.show(job.result())
            except Exception as exc:
                self.reset()
                self.status.object = escape(str(exc))

        job = v.pools["par"].submit(E.analyze, *args)
        job.add_done_callback(lambda done: v._schedule(lambda: finish(done)))

    def show(self, result):
        m, table, aligned, budget = result
        self.status.object = escape(
            f"{m['group']} · {m['start_s']/60:g}–{m['end_s']/60:g} min · "
            f"{m['direction']} through {m['level']:g} {m['unit']} · "
            f"{m['crossed']} crossed / {m['eligible']} eligible of {m['population']} · "
            f"{m['origins']} origins · {m['displacement']} displacements · "
            f"{m['extrema']} extrema ({m['unit']}) · times and residence in seconds")

        def plot(x, y, tips):
            fig = figure(height=290, sizing_mode="stretch_width", x_axis_label=x,
                         y_axis_label=y, tooltips=tips)
            style_fig(fig)
            return fig

        origin = plot("Origin x (km)", "Origin y (km)",
                      [("Parcel", "@parcel"), ("Origin z (km)", "@origin_z_km"),
                       ("First (s)", "@first_s"), ("Residence (s)", "@residence_s")])
        origin.match_aspect = True
        stride = max(1, (len(table) + 199_999) // 200_000)
        if stride > 1:
            self.status.object += f" · Origins drawn every {stride} parcels"
        preview = table.iloc[::stride]
        for crossed, color, label in [(False, "#94a3b8", "No event"), (True, "#38bdf8", "Crossed")]:
            rows = preview[preview.first_s.notna() == crossed]
            if len(rows):
                cols = ["parcel", "origin_x_km", "origin_y_km", "origin_z_km",
                        "first_s", "residence_s"]
                origin.scatter("origin_x_km", "origin_y_km", source=rows[cols],
                               color=color, legend_label=label, size=6, alpha=.7)
        comp = plot("From first crossing (min)", f"Mean {m['response']} ({m['response_unit']})",
                    [("Mean", "@mean"), ("Eligible", "@eligible")])
        data = aligned.assign(minutes=aligned.lag_s / 60)
        comp.line("minutes", "mean", source=data, color="#38bdf8")
        comp.scatter("minutes", "mean", source=data, color="#38bdf8")
        metrics = pn.pane.DataFrame(table.head(300), index=False, max_rows=300,
                                    max_cols=len(table.columns), height=290,
                                    styles={"overflow": "auto"})
        tabs = pn.Tabs(("Origins", origin), ("Composite", comp),
                       ("Parcel metrics", metrics),
                       sizing_mode="stretch_width")
        if budget is not None:
            terms = FieldSelect(name="Mean w budget rate · all sets, including hidden",
                                options={t: t for t in P.BUDGET},
                                value=P.BUDGET[0], width=320)

            def comparison(term):
                rows = budget[budget.term == term]
                fig = plot("Model time (min)", f"{term} ({rows.unit.iloc[0]})",
                           [("Group", "@group"), ("Eligible", "@eligible / @size"),
                            ("Mean", "@mean")])
                for i, (name, group) in enumerate(rows.groupby("group", sort=False)):
                    opts = dict(source=group.assign(minutes=group.time_s / 60),
                                color=Category10[10][i % 10], legend_label=name)
                    fig.line("minutes", "mean", **opts)
                    fig.scatter("minutes", "mean", size=4, **opts)
                fig.legend.click_policy = "hide"
                return fig

            tabs.append(("Group budgets", pn.Column(terms, pn.bind(comparison, terms.param.value))))
        self.output.objects = [tabs, pn.pane.HTML("Parcel metrics preview shows up to 300 rows.")]
        self.result = result
        self.keep.disabled = not m["crossed"]
        self.download.disabled = False

    def subset(self, _):
        if self.result is None:
            return
        m, table, _, _ = self.result
        v = self.viewer
        source = v.psets[m["group"]]["set"]
        ids = table.loc[table.first_s.notna(), "parcel"].to_numpy() - 1
        provenance = dict(event=m, filter=source.selection, parcel_count=v.pf.n)
        v._par_add(P.ParcelSet(ids, source.name + " crossers", provenance=provenance))

    def archive(self):
        meta, table, aligned, budget = self.result
        buf = BytesIO()
        with ZipFile(buf, "w", ZIP_DEFLATED) as out:
            out.writestr("metadata.json", json.dumps(meta, indent=2))
            for name, data in (("parcels", table), ("composite", aligned), ("budgets", budget)):
                if data is not None:
                    out.writestr(name + ".csv", data.to_csv(index=False, na_rep="nan"))
        buf.seek(0)
        return buf
