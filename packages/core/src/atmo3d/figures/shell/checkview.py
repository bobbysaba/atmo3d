"""Nonblocking figure checks in Export. Only a snapshot goes to the drawing worker."""

import html
from functools import partial

import panel as pn

from ...theme import TEXT
from .. import checks, schema, spec as fg
from ..ui.parts import _hint
from . import nodes


class CheckView:
    def __init__(self, dialog):
        self.dialog = dialog
        self.shell = dialog.shell
        self.generation = 0
        self.button = pn.widgets.Button(name="Check figure", height=32, align="end")
        self.minimum = pn.widgets.FloatInput(name="Warn below (pt)", value=7, start=0,
                                             step=0.5, width=135)
        self.results = pn.Column(margin=0, sizing_mode="stretch_width")
        self.button.on_click(lambda e: self.run())
        self.minimum.param.watch(lambda e: self.reset(), "value")

    def reset(self):
        self.generation += 1
        self.button.disabled = False
        self.results.objects = []

    def run(self):
        ed = self.shell.ed
        self.reset()
        generation = self.generation
        doc = ed._figure_now()
        minimum = self.minimum.value
        if minimum is None or minimum < 0:
            self.results.objects = [_hint("Enter a text size of 0 pt or more.")]
            return
        self.button.disabled = True
        self.results.objects = [_hint("Checking the saved figure…")]

        def finish(findings=None, error=None):
            if generation != self.generation:
                return
            self.button.disabled = False
            if error:
                self.results.objects = [_hint("Could not check figure. " + html.escape(error))]
            else:
                self.show(doc, findings)

        def job():
            try:
                data = ed.panel_data(doc)
                if data is None or (any(p["kind"] in ("th", "line") for p in doc["panels"])
                                    and ed.series_pending()):
                    raise ValueError("Data still loading. Try again when the preview is ready.")
                findings = checks.check(doc, data, minimum)
            except Exception as exc:  # noqa: BLE001
                ed.v._schedule(partial(finish, error=str(exc) or type(exc).__name__))
                return
            ed.v._schedule(partial(finish, findings))

        ed.v.pools["fig"].submit(job)

    def show(self, doc, findings):
        letters = nodes.letters(doc)
        fmt = doc.get("export", {}).get("format", "png").upper()
        mode = "PNG" if fmt == "PNG" else f"PNG estimate for {fmt}"
        times = list(dict.fromkeys(t for _, t in fg.time_refs(doc)))
        when = "Saved figure"
        if times:
            when += " at " + ", ".join(f"{t:g}" for t in times[:4]) + " s"
            if len(times) > 4:
                when += f" and {len(times) - 4} more times"
        if self.shell._dt is not None:
            when += " (preview scrubber ignored)"
        summary = "1 warning" if len(findings) == 1 else f"{len(findings)} warnings"
        if not findings:
            summary = "No warnings"
        rows = [_hint(f"<b>{summary}</b> · {html.escape(when)} · {html.escape(mode)}")]
        for item in findings:
            name = "Figure" if item.panel is None else f"Panel {letters[item.panel]}"
            if item.other is not None:
                name += f" / {letters[item.other]}"
            row = schema.row_for(item.setting, "fill") if item.layer is not None else \
                schema.BY_KEY.get(item.setting)
            go = pn.widgets.Button(name=row.label if row else "Open panel",
                                   height=28, button_type="light")
            go.on_click(lambda e, r=row, hit=item: self.jump(r, hit))
            rows.append(pn.Row(pn.pane.HTML(html.escape(f"{name} · {item.message}"),
                                            styles={"color": TEXT}, sizing_mode="stretch_width"), go))
        rows.append(_hint("Checked layout text, image edges, title and tick overlaps between "
                          "panels, linked scales, missing panels and known fill units. Checks skip annotations, "
                          "insets, embedded images and fields without unit metadata. "
                          "Use the preview’s colour-vision menu for a visual review."))
        self.results.objects = rows

    def jump(self, row, hit):
        from ..schema.where import Where
        from ..ui.clicked import nearest
        from .docedit import panel_by_id
        pid = hit.panel
        if hit.layer is not None:
            panel = panel_by_id(self.shell.doc, pid)
            where = Where("panel", panel["kind"], pid, layer=hit.layer)
        else:
            where = nearest(self.shell.doc, row, pid) if row else None
        self.dialog.dlg.hide()
        if where is not None:
            self.shell.frame.find.pick(row, where)
        elif pid is not None:
            self.shell.select(f"panel:{pid}")
