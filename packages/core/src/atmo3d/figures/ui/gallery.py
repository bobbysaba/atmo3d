"""Layout thumbnails and input choices in New figure."""

import html
import math
import os
from functools import partial
from urllib.parse import quote

import panel as pn

from ...viewer.fieldmenu import FieldSelect
from .. import spec as fg, starters
from .parts import _grid

LAYOUTS = {"custom": "Custom", "evolution": "Time evolution", "section": "Plan + section",
           "compare": "Compare runs"}


def thumbnail(key, selected):
    """Small grid diagrams. A button covers both the diagram and its caption."""
    rows, cols = {"custom": (1, 1), "evolution": (2, 3), "section": (1, 2),
                  "compare": (3, 2)}[key]
    parts = []
    for r in range(rows):
        for c in range(cols):
            w, h = 108 / cols, 48 / rows
            color = "#29415a" if key == "custom" else (
                "#db9477" if r == 2 else ["#347ba2", "#439d99", "#66afbf"][(r + c) % 3])
            parts.append(f'<rect x="{c*w+2}" y="{r*h+2}" width="{w-4}" height="{h-4}" '
                         f'rx="2" fill="{color}"/>')
    path = {"custom": "M44 24h20 M54 14v20", "section": "M6 30L48 17 M60 37Q81 1 90 25L101 30",
            "evolution": "M8 14l15 -5 M44 14l18 -5 M80 14l20 -5 M8 38l20 -5 M44 38l21 -5 M80 38l22 -5",
            "compare": "M15 8h24 M69 8h24 M15 24h24 M69 24h24 M23 40h8 M77 40h8"}[key]
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 108 48">' + "".join(parts)
           + f'<path d="{path}" stroke="#ebf9ff" stroke-width="2" fill="none"/></svg>')
    edge, bg = ("#22d3ee", "#153141") if selected else ("#34475f", "#161d2b")
    return (f".bk-btn {{background: {bg} url('data:image/svg+xml,{quote(svg)}') center 5px / "
            f"108px 48px no-repeat !important; border: 1px solid {edge} !important; "
            "color:#e2edf7 !important; padding:52px 2px 0 !important; height:100% !important;}")


def outputs(run):
    return {f"{i + 1} · {float(t) / 60:.6g} min": i for i, t in enumerate(run.times)}


class Gallery:
    def __init__(self, ed, custom):
        self.ed, self.custom = ed, custom
        self.layout = "custom"
        self.busy = False
        self.other = None
        self.generation = 0
        self.cards = {}
        for key, name in LAYOUTS.items():
            b = pn.widgets.Button(name=name, height=80, margin=3)
            b.on_click(lambda e, k=key: self.choose(k))
            self.cards[key] = b
        self.strip = _grid(*self.cards.values(), n=4)
        self.run = pn.widgets.Select(name="Second run")
        self.output = pn.widgets.Select(name="Viewer run output")
        self.match = pn.widgets.Select(name="Second run output")
        self.first = FieldSelect(name="Field")
        self.second = FieldSelect(name="Second field")
        self.height = pn.widgets.FloatInput(name=f"Height ({ed.run.height_units})",
                                            value=1, start=0, step=0.25)
        self.zeros = [pn.widgets.FloatInput(name=f"{name} zero (min)", value=0, step=1)
                      for name in ("Viewer run", "Second run")]
        self.reverse = pn.widgets.Checkbox(name="Swap control and experiment")
        self.subtract = pn.widgets.Checkbox(name="Include difference", value=True)
        self.note = pn.pane.HTML("", sizing_mode="stretch_width", margin=(4, 8))
        self.inputs = pn.Column(_grid(self.run, self.output, self.match),
                                _grid(self.first, self.second, self.height),
                                _grid(*self.zeros, self.subtract), self.reverse,
                                self.note, margin=0, visible=False)
        self.run.param.watch(self.load, "value")
        for w in (self.output, self.match, self.first, self.second, self.height, self.reverse,
                  self.subtract, *self.zeros):
            w.param.watch(lambda e: self.refresh(), "value")

    def choose(self, key):
        self.generation += 1
        self.layout = key
        ed = self.ed
        for k, b in self.cards.items():
            b.stylesheets = [thumbnail(k, k == key)]
        self.custom.visible = key == "custom"
        self.inputs.visible = not self.custom.visible
        ed.qs_go.disabled = False
        if key == "custom":
            return
        self.busy = True
        compare = key == "compare"
        for w in (self.run, self.match, self.second, self.reverse, self.subtract, *self.zeros):
            w.visible = compare
        self.output.param.update(options=outputs(ed.run), value=ed.v.t)
        self.output.name = "Include output" if key == "evolution" else "Viewer run output"
        self.other = None
        self.error = ""
        if compare:
            options = {"Choose a run…": ""}
            options.update({r["path"]: r["path"] for r in ed.shell.doc["runs"]
                            if r["path"] != ed.run.path})
            options.update(ed._other_runs(set(options.values()) | {ed.run.path}))
            self.run.param.update(options=options, value="")
            self.match.param.update(options={"Match elapsed time": -1}, value=-1)
            self.zeros[0].value = self.zero(ed.run)
            self.zeros[1].value = 0
            self.reverse.value = False
            self.subtract.value = True
            self.subtract.disabled = False
        self.fields()
        self.busy = False
        self.refresh()

    def zero(self, run):
        return next((float(r.get("t0_min") or 0) for r in self.ed.shell.doc["runs"]
                     if r["path"] == run.path), 0.0)

    def fields(self):
        F = self.ed.F
        groups = F.groups(3 if self.layout == "section" else None)
        if self.other:
            groups = {k: {name: f for name, f in g.items() if f in self.other[1]}
                      for k, g in groups.items()}
            groups = {k: g for k, g in groups.items() if g}
        self.first.groups = groups
        choices = [v for v in self.first.values if v in F]
        preferred = [self.first.value, self.ed.qs_field.value, F.role("refl"), F.role("cref")]
        self.first.value = next((f for f in preferred if f in choices), next(iter(choices), None))
        self.second.groups = {"": {"One field only": ""}, **groups}
        self.second.value = next((f for f in [F.role("w"), *choices]
                                  if f in choices and f != self.first.value), "")

    def load(self, event):
        if self.busy:
            return
        self.generation += 1
        token = self.generation
        self.other = None
        self.error = "Opening the second run…" if event.new else ""
        self.refresh()
        if not event.new:
            return

        def done(pair=None, error=""):
            if token != self.generation:
                return
            self.other, self.error = pair, error
            self.busy = True
            if pair:
                self.match.param.update(options={"Match elapsed time": -1, **outputs(pair[0])}, value=-1)
                self.zeros[1].value = self.zero(pair[0])
                self.fields()
            self.busy = False
            self.refresh()

        def job():
            try:
                pair = self.ed.open_run(event.new)
            except Exception as exc:  # noqa: BLE001
                self.ed.v._schedule(partial(done, error=f"Could not open the second run. {exc}"))
                return
            self.ed.v._schedule(partial(done, pair))

        self.ed.v.pools["fig"].submit(job)

    def settings(self):
        ed = self.ed
        run, F = ed.run, ed.F
        compare = self.layout == "compare"
        if not run.grid or (compare and self.other and not self.other[0].grid):
            raise ValueError("These layouts need gridded data. Choose a gridded run or use Custom.")
        if compare and not self.other:
            raise ValueError(self.error or "Choose a second run. If it is missing, add it in Runs first.")
        fields = [self.first.value]
        if compare and self.second.value:
            fields.append(self.second.value)
        if not fields[0]:
            reason = "This run has no three-dimensional field for a section." if self.layout == "section" \
                else "No shared fields." if compare else "No fields available."
            raise ValueError(reason)
        if len(set(fields)) < len(fields):
            raise ValueError("Choose two different fields or select One field only.")
        pairs = [(run, F), self.other] if compare else [(run, F)]
        volumes = [r for r, catalog in pairs if any(catalog[f].ndim == 3 for f in fields)]
        self.height.visible = bool(volumes)
        height = self.height.value
        for r in volumes:
            starters.validate_height(r, height)
        times = [float(run.times[self.output.value])]
        info = ", ".join(f"{f} ({F[f].units or 'units unknown'})" for f in fields)
        args = dict(layout=self.layout, fields=fields, height=height, times=times)
        if self.layout == "evolution":
            ts = starters.evolution_times(run, self.output.value)
            args["times"] = ts
            rows = 1 if len(ts) <= 3 else 2
            text = f"{rows} × {-(-len(ts) // rows)} · {len(ts)} outputs, {ts[0]/60:g}–{ts[-1]/60:g} min"
        elif self.layout == "section":
            text = "1 × 2 · Plan view and an east–west section through the domain centre"
        else:
            zeros = [w.value for w in self.zeros]
            if any(z is None or not math.isfinite(z) for z in zeros):
                raise ValueError("Enter both time zeros in model minutes.")
            other = self.other[0]
            i = self.match.value
            if i == -1:
                i = fg.tindex(other, times[0] + 60 * (zeros[1] - zeros[0]))
                if i is None:
                    raise ValueError("No matching output. Adjust time zero or pick a second output "
                                     "to show the originals without subtraction.")
            times.append(float(other.times[i]))
            issue = starters.difference_issue((run, F), self.other, fields, times, zeros)
            diff = self.subtract.value and not issue
            self.subtract.disabled = bool(issue)
            args.update(other=self.other, zeros=zeros, reverse=self.reverse.value, differences=diff)
            labels = [f"{os.path.basename(r.path)} at {t/60:g} min"
                      for r, t in zip((run, other), times)]
            if self.reverse.value:
                labels.reverse()
            order = "Experiment − control" if diff else "Originals only"
            text = f"{2 + int(diff)} × {len(fields)} · Control {labels[0]} · Experiment {labels[1]}"
            text += f" · {order}"
            if issue:
                return args, f"{text} · {info}. {issue}"
        return args, f"{text} · {info}"

    def refresh(self):
        if self.busy or self.layout == "custom":
            return
        try:
            _, text = self.settings()
            self.ed.qs_go.disabled = False
        except ValueError as exc:
            text = str(exc)
            self.ed.qs_go.disabled = True
        self.note.object = html.escape(text)
