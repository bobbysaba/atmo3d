"""The Export dialog: where and how the image is saved, an animation, and the figure as a template.
The saving itself is the FigureEditor's (FigureExport, FigureAnimation, FigureStyle), which takes
the document: its widgets here are copies that write to the editor's.  The image's settings (format, DPI, background, fit, margin) are the
document's, written with its other edits, so Undo takes them back."""

import html
import os
from functools import partial

import panel as pn

from ... import config
from .. import spec as fg, tablefile
from ..spec import research
from ..ui.parts import SECTION, _grid, _hint
from ...theme import DIALOG_DARK
from .multirun import ApplyRuns
from .checkview import CheckView


class ExportDialog:
    def __init__(self, shell):
        self.shell, self.ed = shell, shell.ed
        ed = self.ed
        self.path = self._copy(ed.path)
        self.more = self._copy(ed.save_more)
        self.save = pn.widgets.Button(name="Save", icon="device-floppy", button_type="primary",
                                      height=32, align="end", margin=(5, 3),
                                      description="Save the image, and the figure's settings to "
                                                  "reopen it")
        self.dl = pn.widgets.FileDownload(callback=ed._download, filename="figure.png",
                                          label="Download", icon="download", button_type="primary",
                                          button_style="outline", height=32, align="end", margin=(5, 3))
        self.caption = pn.widgets.TextAreaInput(name="Caption draft", rows=4,
                                                sizing_mode="stretch_width")
        self.inventory = pn.pane.HTML(sizing_mode="stretch_width", margin=(4, 8),
                                      styles={"overflow-wrap": "anywhere"})
        self.more.param.watch(lambda e: self._names(), "value")
        self.save.on_click(lambda e: self._save())
        self.path.param.watch(lambda e: self._names(), "value")
        self.rows = pn.Column(margin=0, sizing_mode="stretch_width")
        self.body = pn.Column(margin=0, sizing_mode="stretch_width", scroll="y-auto",
                              styles={"max-height": "82vh"})
        self.dlg = pn.Modal(self.body, width=640, margin=10, stylesheets=[DIALOG_DARK])
        self.checks = CheckView(self)
        self._built = False

    # ------------------------------------------------------------ copies of the editor's widgets
    @staticmethod
    def _copy(src):
        """A copy of an editor's widget: each follows the other."""
        w = src.clone(visible=True, disabled=False)

        def put(to):
            return lambda ev: setattr(to, "value", ev.new)

        w.param.watch(put(src), "value")
        src.param.watch(put(w), "value")
        return w

    @staticmethod
    def _echo(src):
        """A pane saying what an editor's pane says."""
        w = pn.pane.HTML(src.object, margin=(0, 8), sizing_mode="stretch_width")
        src.param.watch(lambda ev: setattr(w, "object", ev.new), "object")
        return w

    def _build(self):
        """The widgets that aren't the image's: made the first time the dialog opens."""
        ed = self.ed
        self.an_end = self._copy(ed.an_end)
        self.an_fmt = self._copy(ed.an_fmt)
        self.an_path = self._copy(ed.an_path)
        self.an_path.name = "Save path"
        self.an_path.placeholder = "blank: <Save as>.gif or .mp4"
        self.an_fmt.param.watch(lambda ev: setattr(self.an_loop, "visible", ev.new == "gif"),
                                "value")
        ed.an_end.param.watch(lambda ev: setattr(self.an_end, "options", ev.new), "options")
        self.an_go = pn.widgets.Button(name="Save animation", icon="movie", button_type="primary",
                                       height=32)
        self.an_stop = pn.widgets.Button(name="Stop", button_type="light", button_style="outline",
                                         height=32, disabled=True)
        self.an_go.on_click(lambda e: self._animate())
        self.an_stop.on_click(lambda e: ed._stop_anim())
        for src, w in ((ed.an_go, self.an_go), (ed.an_stop, self.an_stop)):
            src.param.watch(lambda ev, w=w: setattr(w, "disabled", ev.new), "disabled")
        self.an_loop = self._copy(ed.an_loop)
        self.anim = pn.Card(
            _hint("The figure redrawn at successive output times from the panels' own times: every "
                  "panel steps forward together, storm-centred panels and soundings follow the "
                  "storm, and each 3D scene turns by its own orbit. Time–height plots and time "
                  "series show every time already, so they stay as they are. The frames start "
                  "from the saved time, not the preview scrubber's. Saved at <i>Save path</i>, "
                  "or <code>&lt;Save as&gt;.gif</code> / <code>.mp4</code> if it is blank."),
            _grid((self.an_path, 3)), _grid(self.an_fmt), self._echo(ed.an_fmt_note),
            _grid(self._copy(ed.an_step), self.an_end, self._copy(ed.an_fps)), self._echo(ed.an_count),
            _grid(self._copy(ed.an_dpi), self.an_loop, self._copy(ed.an_frames)),
            pn.Row(self.an_go, self.an_stop, margin=0), title="Animation (GIF or video)", collapsed=True,
            **SECTION)
        self.anim.param.watch(lambda ev: ev.new or ed._anim_refresh(), "collapsed")
        self.tpl_go = pn.widgets.Button(name="Save as template", button_type="light",
                                        button_style="outline", height=32, align="end")
        self.tpl_go.on_click(lambda e: self._template())
        self.tpl_said = pn.pane.HTML(margin=(0, 8), sizing_mode="stretch_width")
        self.template = pn.Card(
            _hint("A template keeps the figure's panels, layers and look without its runs: New "
                  "applies it to the run shown, its times moved to the map's time (as far apart as "
                  "they were). What only another run had is left out. Saved in "
                  f"<code>{fg.templates_dir()}</code>."),
            _grid((self._copy(ed.tpl_name), 2), self.tpl_go), self.tpl_said,
            title="Template", collapsed=True, **SECTION)
        self.tb_csv = pn.widgets.Checkbox(name="CSV", value=True, margin=(8, 8))
        self.tb_tex = pn.widgets.Checkbox(name="LaTeX", value=True, margin=(8, 8))
        self.tb_go = pn.widgets.Button(name="Save tables", icon="table", button_type="light",
                                       button_style="outline", height=32, align="end")
        self.tb_go.on_click(lambda e: self._tables())
        self.tb_said = pn.pane.HTML(margin=(0, 8), sizing_mode="stretch_width")
        self.tables = pn.Card(
            _hint("The figure's table panels as text, with the numbers the figure shows (rounded as "
                  "drawn, same rows and columns). Saved beside the image as <code>&lt;Save "
                  "as&gt;_table.csv</code> and <code>.tex</code> (a letter is added when there are "
                  "several tables). The LaTeX is a <code>tabular</code> that needs "
                  "<code>booktabs</code>; <code>atmo3d render --tables</code> does the same "
                  "without the viewer."),
            pn.Row(self.tb_csv, self.tb_tex, self.tb_go, margin=0), self.tb_said,
            title="Tables (CSV, LaTeX)", collapsed=True, visible=False, **SECTION)
        self.runs = ApplyRuns(self.shell)
        self.body.objects = [
            pn.pane.HTML('<div class="cv-maptitle" style="font-size:16px"><b>Export the figure'
                         '</b></div>', margin=(0, 4)),
            self.path, self.rows,
            _hint("Publishers usually ask for 300–600 DPI, or PDF / EPS for line art."),
            self.more, self.caption, self.inventory,
            _hint("The script (<code>scripts/&lt;name&gt;.py</code>) redraws the figure without the "
                  "viewer, from the data and drawing code it adds to <code>_src/</code>."),
            pn.Row(self.save, self.dl, self.checks.button, self.checks.minimum),
            self.checks.results, self.anim, self.tables, self.template, self.runs.card]
        self._built = True

    # ------------------------------------------------------------ opening it
    def open(self):
        self.checks.reset()
        if not self._built:
            self._build()
        self.shell.ed.path.value = self._default_path()
        self.caption.value = self.shell.doc.get("caption", research.caption(self.shell.doc))
        self._show_rows()
        self._names()
        self.tables.visible = any(p["kind"] == "table" for p in self.shell.doc["panels"])
        self.tb_said.object = ""
        self.runs.refresh()
        if not self.anim.collapsed:
            self.ed._anim_refresh()
        self.dlg.show()

    def _default_path(self):
        """Where to save: a figure of several runs has no folder of its own: the last folder used
        for one, else the user chooses."""
        ed = self.ed
        cur = config.expand(ed.path.value.strip())
        if len(self.shell.doc.get("runs") or []) > 1 and \
                (not cur or os.path.dirname(cur) == ed._fig_dir):
            last = config.state("last_multi_run_dir")
            return os.path.join(last, os.path.basename(cur) or "figure") if last else ""
        return ed.path.value

    def _show_rows(self):
        """The image's settings (the schema's Export rows), from the document."""
        from ..schema.where import Where
        from ..ui import drawer as D
        from ..ui.host import ShellHost
        dialog, where = self, Where("figure")

        class Host(ShellHost):
            def edit(self, fn):  # (the dialog's own drawer, and the download's name, follow)
                super().edit(fn)
                drawer.refresh()
                dialog._names()

        rows = [r for r in D.rows_at(self.shell.doc, where) if r.section == "Export"]
        drawer = D.Drawer(Host(self.shell), where, rows, fallback=self.shell.frame.fresh(),
                          opened=("Export",))
        self.drawer = drawer
        self.rows.objects = [drawer.panel]

    def _names(self):
        doc = self.shell.doc or {}
        fmt = (doc.get("export") or {}).get("format", "png")
        self.dl.filename = f"{os.path.basename(self.path.value or '') or 'figure'}.{fmt}"
        self.save.disabled = not (self.path.value or "").strip()
        bundled = self.more.value
        self.caption.visible = bundled
        out = fg.bundle_paths(doc, config.expand((self.path.value or "").strip() or "figure"))
        files = ", ".join(research.inventory(out, bundled).values())
        mode, needs = research.replay_info(doc, bundled)
        paths = ", ".join(r.get("path", "") for r in doc.get("runs", []))
        label = {"original-runs-required": "original runs required", "custom-code": "custom code"}
        self.inventory.object = (
            f"<b>Save · {html.escape(label.get(mode, mode))}</b><br>{html.escape(files)}"
            f"<br>{html.escape(needs)}<br>Settings and any script or manifest disclose run paths."
            f" Reopening in the editor requires the runs.<br>{html.escape(paths)}")

    # ------------------------------------------------------------ doing it
    def _save(self):
        self.dlg.hide()  # (progress is above the preview; "replace?" is a dialog too)
        self.ed._save(self.more.value, caption=self.caption.value)

    def _animate(self):
        self.dlg.hide()
        self.ed._on_anim()

    def _template(self):
        ed = self.ed
        ed._save_template()
        self.tpl_said.object = ed.msg.object

    def _tables(self):
        """Save the table panels as CSV / LaTeX beside the image (the document as it is saved)."""
        ed = self.ed
        base = config.expand(self.path.value.strip())
        want = (self.tb_csv.value, self.tb_tex.value)
        if not base or not any(want):
            self.tb_said.object = "Choose where to save (Save as) and at least one format."
            return
        doc = ed._figure_now()

        def say(text, err=False):
            col = ' style="color:#f87171"' if err else ""
            self.tb_said.object = f"<span{col}>{text}</span>"
            ed._msg(text, err)

        def job():
            try:
                data = ed.panel_data(doc)
                if data is None:
                    return
                files = tablefile.table_paths(doc, data, base, *want)
                if not files:
                    ed.v._schedule(partial(say, "No table panel with values to save.", True))
                    return
                ed.v._schedule(partial(confirmed, list(files)))
            except Exception as e:  # noqa: BLE001
                ed.v._schedule(partial(say, f"Could not save tables: {html.escape(str(e))}", True))

        def confirmed(paths):
            ed.v.confirm.ask(paths, lambda: ed.v.pools["fig"].submit(write))

        def write():
            try:
                done = tablefile.save_tables(doc, ed.panel_data(doc), base, *want)
                ed.v._schedule(partial(say, "Saved " + ", ".join(
                    f"<code>{html.escape(p)}</code>" for p in done)))
            except Exception as e:  # noqa: BLE001
                ed.v._schedule(partial(say, f"Could not save tables: {html.escape(str(e))}", True))

        say('<span class="busy">● Reading the tables…</span>')
        ed.v.pools["fig"].submit(job)
