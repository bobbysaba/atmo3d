"""Run picker (the home page, and the "Open a run" dialog): a search box, a row of
data-type filters and one list of runs.

The list holds your recent runs (a section of their own, first) and the runs found under
the runs_root setting; each row shows the run's data type, its name, a few words on it
(models.summary, e.g. "43 volumes") and its folder.  The filters above the list come from
the data-type registry (All, then every data type that has runs in the list, with
counts): a data type a package adds appears there without a change here.  Typing filters
the list by name or folder, and a folder typed or pasted with a "/" at the end (or Enter)
lists the runs inside it instead.  Shared folders (see config.searchable) are never
searched.  The "Read as" box says which model's output to look for (auto-detect: any).
Opening a run (the Open button, Enter, or a double click) reloads the page with ?run=
(and ?model= when one was chosen).

A run's data type comes from the search that found it (models.runs_in remembers which
model's looks() matched), else from one listing of its folder (models.kind): the
filters add no reads of their own.  The few words on a run are read for the rows shown
only, and kept for a few minutes.

A data type can add another way to get a run (register_source): a button under "Get
data" that shows the data type's own panel in the list's place, e.g. the radar's "NEXRAD
from AWS…", which downloads volumes into a folder and then opens that folder as if it
were picked."""

import html
import json
import os
import time

import panel as pn
import param
from panel.custom import JSComponent

from .. import config, public, registry
from ..core import models
from ..theme import CSS, DIALOG_DARK, GRID, MUTED, POINT_COLORS, RAISED, TEXT


def _html(text="", **kw):
    return pn.pane.HTML(text, stylesheets=[CSS], **kw)


SEPS = tuple(dict.fromkeys(("/", os.sep)))  # (Windows takes / as well as \\)


def _norm(path):
    return os.path.normcase(os.path.normpath(path))


def _is_path(text):
    """A typed path rather than words to filter by: /…, ~…, $…, and on Windows C:… or
    \\…."""
    if public.ACTIVE:  # (the demo lists its own runs: text only filters them)
        return False
    return text[:1] in ("~", "$") + SEPS or (
        os.name == "nt" and len(text) > 1 and text[1] == ":" and text[0].isalpha())


_SOURCES = []  # [(label, tip, build)]: register_source


def register_source(label, tip, build):
    """Add a button under "Get data" in every run picker (a data type's register() calls
    it).

    build(done, back) -> a panel object shown in the list's place when the button is
    clicked (built once per picker).  done(path) opens the run in folder `path` as if it
    were picked; back() shows the list again.  A label registered again replaces the
    old entry."""
    for i, (lb, _, _) in enumerate(_SOURCES):
        if lb == label:
            _SOURCES[i] = (label, tip, build)
            return
    _SOURCES.append((label, tip, build))


def sources():
    """The registered sources [(label, tip, build)] (once the data types have loaded)."""
    models.load()
    return list(_SOURCES)


def _shared(folder):
    return (f"Not searching {folder}: it is a shared folder, and looking through it "
            "would list every user's folders. Type the path of a folder of your own.")


# ------------------------------------------------------------------ rows
MAX_ROWS = 80  # rows drawn at once (the rest: type to narrow, or pick a data type)
SUMMARY_SECONDS = 300.0
_SUMMARIES = {}  # (what, normalized path) -> (time, words): models.summary/name of rows
BADGE_COLORS = POINT_COLORS + ["#c084fc", "#fb923c", "#2dd4bf", "#f87171"]


def _cached(path, key, what):
    """models.summary or models.name of a run (its data type known: no detection),
    kept a while."""
    if not key:
        return ""
    n, now = (what, _norm(path)), time.time()
    got = _SUMMARIES.get(n)
    if got is None or now - got[0] > SUMMARY_SECONDS:
        if len(_SUMMARIES) > 5000:
            _SUMMARIES.clear()
        try:
            words = getattr(models, what)(path, key)
        except Exception:  # (a run that cannot be read: no words, still listed)
            words = ""
        got = _SUMMARIES[n] = (now, words)
    return got[1]


def _summary(path, key):
    return _cached(path, key, "summary")


def _name(path, key):
    """The run's name in its row (Model.name: e.g. a radar's date), else its folder's."""
    return _cached(path, key, "name") or os.path.basename(path.rstrip("/\\")) or path


def badge_color(key):
    """A data type's colour in the list (by its place in the registry)."""
    keys = list(models.MODELS)
    return BADGE_COLORS[keys.index(key) % len(BADGE_COLORS)] if key in keys else MUTED


def _label_of(key):
    m = models.MODELS.get(key) if key else None
    return m.label if m is not None else "Unknown"


class RunList(JSComponent):
    """The list of runs: rows (built in Python, `html`), one of them selected (`value`,
    a run path).  A click selects a row, a double click or Enter opens it (`opened`:
    [path, n]); the arrow keys move the selection."""

    html = param.String(default="")
    value = param.String(default="")
    opened = param.List(default=[])
    list_px = param.Integer(default=300)

    _esm = r"""
export function render({ model, el }) {
  const root = document.createElement('div');
  root.className = 'rl'; root.tabIndex = 0; el.append(root);
  const rows = () => [...root.querySelectorAll('.row')];
  function mark(scroll) {
    for (const r of rows()) {
      const on = r.dataset.path === model.value;
      r.classList.toggle('sel', on);
      if (on && scroll) r.scrollIntoView({ block: 'nearest' });
    }
  }
  function draw() {
    root.style.height = model.list_px + 'px';
    root.innerHTML = model.html;
    mark(true);
  }
  function open(path) { model.value = path; model.opened = [path, Date.now()]; }
  root.addEventListener('click', (e) => {
    const r = e.target.closest('.row'); if (!r) return;
    model.value = r.dataset.path; mark(false);
  });
  root.addEventListener('dblclick', (e) => {
    const r = e.target.closest('.row'); if (r) open(r.dataset.path);
  });
  root.addEventListener('keydown', (e) => {
    const rs = rows(); if (!rs.length) return;
    let i = rs.findIndex(r => r.dataset.path === model.value);
    if (e.key === 'Enter') { if (i >= 0) open(rs[i].dataset.path); e.preventDefault(); return; }
    if (e.key === 'ArrowDown') i = Math.min(rs.length - 1, i + 1);
    else if (e.key === 'ArrowUp') i = Math.max(0, i - 1);
    else return;
    e.preventDefault(); model.value = rs[i].dataset.path; mark(true);
  });
  model.on('html', draw);
  model.on('list_px', draw);
  model.on('value', () => mark(true));
  draw();
}
"""

    _stylesheets = [f"""
.rl {{ overflow-y: auto; box-sizing: border-box; border: 1px solid {GRID};
  border-radius: 8px; background: #0d131e; outline: none; padding: 2px 0;
  font-size: 13px; color: {TEXT}; }}
.rl:focus-visible {{ border-color: rgba(34,211,238,.6); }}
.sec {{ font-size: 11px; letter-spacing: .08em; text-transform: uppercase; font-weight: 600;
  color: {MUTED}; padding: 8px 12px 4px 12px; }}
.row {{ display: grid; grid-template-columns: 96px minmax(0, 1.4fr) minmax(0, .8fr)
  minmax(0, 1.2fr); gap: 12px; align-items: center; padding: 6px 12px; cursor: pointer;
  border-left: 2px solid transparent; }}
.row:hover {{ background: {RAISED}; }}
.row.sel {{ background: rgba(34,211,238,.12); border-left-color: #22d3ee; }}
.badge {{ justify-self: start; max-width: 100%; box-sizing: border-box; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; font-size: 11px; font-weight: 600;
  padding: 1px 8px; border-radius: 999px; color: var(--c);
  border: 1px solid color-mix(in srgb, var(--c) 55%, transparent);
  background: color-mix(in srgb, var(--c) 14%, transparent); }}
.name {{ font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.name .star {{ color: #fbbf24; font-weight: 400; margin-left: 6px; font-size: 11px; }}
.sum, .dir {{ color: {MUTED}; font-size: 12px; overflow: hidden; text-overflow: ellipsis;
  white-space: nowrap; }}
.dir {{ direction: rtl; text-align: left; }}
.more, .empty {{ color: {MUTED}; font-size: 12px; padding: 10px 12px; }}
.empty {{ padding: 40px 12px; text-align: center; }}
"""]


class RunPicker:
    """`body` holds the controls; `modal` wraps them in a dialog (with `extra` below).

    on_open(path), when given, is called with the chosen run instead of opening it in
    the browser (e.g. the figure editor adding a run); exclude() -> paths left out of
    the list (besides `current`); compact: a shorter list that fills its column; width:
    the list's width (the home page's is wider than the dialog's)."""

    def __init__(self, current=None, extra=(), on_open=None, open_label="Open run",
                 exclude=None, compact=False, width=640):
        self.current, self.on_open, self.exclude = current, on_open, exclude
        size = dict(sizing_mode="stretch_width") if compact else {}
        wide = {} if compact else dict(width=width)
        self.query = pn.widgets.TextInput(
            placeholder="Search runs by name or folder, or paste a folder "
                        "(e.g. /scratch/you/cm1/run1)",
            width=None if compact else max(200, width - 250), margin=(5, 10, 5, 0), **size)
        self.model = pn.widgets.Select(options=models.choices(), value=models.AUTO,
                                       width=110 if compact else 120, margin=(5, 10, 5, 0),
                                       description="Read as: which model's output to look "
                                                   "for (auto-detect: any model atmo3d reads)")
        self.open = pn.widgets.Button(name=open_label, button_type="primary", width=110,
                                      disabled=True, margin=(5, 0))
        # the data-type filters: All, then each data type with runs in the list
        self.kinds = pn.widgets.RadioButtonGroup(
            options={"All": ""}, value="", button_type="light", button_style="outline",
            margin=(4, 0, 6, 0), visible=False,
            description="Show the runs of one data type")
        self.list = RunList(list_px=170 if compact else 330, margin=(2, 0), **wide, **size)
        self.list.options = {}  # {label: path} of the runs listed (in order)
        self.msg = _html()
        # navigation happens in the browser: the new session opens the run from ?run=
        self.go = pn.widgets.TextInput(visible=False)
        self.go.jscallback(value="""
            const v = (cb_obj.value || '').trim();
            if (!v) return;
            const [p, m] = JSON.parse(v);
            const q = new URLSearchParams(window.location.search);
            q.set('run', p); q.delete('t'); q.delete('session');
            if (m && m !== 'auto') q.set('model', m); else q.delete('model');
            window.location.search = q.toString();
        """)
        self._main = pn.Column(pn.Row(self.query, self.model, self.open, margin=0, **size),
                               self.kinds, self.list, self.msg, margin=0, **size)
        self._other = pn.Column(margin=0, visible=False, **size)
        self._built = {}  # source label -> its panel
        buttons = []
        for label, tip, build in sources():
            b = pn.widgets.Button(name=label, button_type="light", button_style="outline",
                                  description=tip, margin=(4, 8, 4, 0))
            b.on_click(lambda e, lb=label, fn=build: self._show_source(lb, fn))
            buttons.append(b)
        self._sources = pn.Row(
            _html('<div class="cv-h" style="margin:0 6px 0 0">Get data</div>',
                  margin=(10, 8, 4, 0)), *buttons, margin=(8, 0, 0, 0), visible=bool(buttons),
            styles={"border-top": f"1px solid {GRID}"})
        self._main.append(self._sources)
        if public.ACTIVE:  # (the demo's runs: nothing to fetch, nothing to read as)
            self.query.placeholder = "Search the demo's runs"
            public.hide(self._sources, self.model)
        self.body = pn.Column(self._main, self._other, self.go, margin=0, **size)
        self.modal = pn.Modal(
            _html('<div class="cv-maptitle" style="font-size:16px"><b>Open a run</b>'
                  '</div>'),
            self.body, *extra, width=width + 40, margin=10, stylesheets=[DIALOG_DARK])

        self.selected, self._hint = "", ""
        self._known = []  # runs under runs_root, from the last scan
        self._complete = True
        self._under = {}  # folder -> runs found under it (typed folders)
        self._busy = False
        self.query.param.watch(lambda e: self._refresh(), "value_input")
        self.model.param.watch(lambda e: self.rescan(), "value")
        self.kinds.param.watch(lambda e: self._busy or self._refresh(), "value")
        self.list.param.watch(self._on_list, "value")
        self.list.param.watch(self._on_opened, "opened")
        self.open.on_click(lambda e: self._open())
        self.query.param.watch(lambda e: self._on_enter(), "enter_pressed")
        self._refresh()  # recent runs until the first scan

    def show(self):
        self.rescan()
        self.modal.show()

    def rescan(self):
        """Look again for the runs under the runs_root setting."""
        self.set_known(*config.scan_runs(config.get("runs_root"), model=self.model.value))

    def set_known(self, runs, complete=True):
        """The runs under runs_root (from a scan made elsewhere)."""
        self._known, self._complete = list(runs), complete
        self._under.clear()
        self._refresh()

    # ------------------------------------------------------------------ list
    def _label(self, run, base=None):
        roots = [base] if base else [config.expand(r) for r in config.get("runs_root")]
        for r in roots:
            r = os.path.normpath(r)
            if os.path.normpath(run).startswith(r.rstrip(os.sep) + os.sep):
                return os.path.relpath(run, r).replace(os.sep, "/")  # (the same on any OS)
        return run

    def _runs_under(self, folder):
        if folder not in self._under:
            self._under[folder] = config.scan_runs([folder], seconds=2.0,
                                                   model=self.model.value)
        return self._under[folder]

    def kind(self, run):
        """The data type (a model key, "" if none) run `run` is listed under."""
        return registry.chosen(run) or models.kind(run, self.model.value)

    def _refresh(self, search=False):
        text = (self.query.value_input or "").strip()
        pick, recent = None, ()
        if _is_path(text):
            every, runs, hint, pick, base = self._folder_runs(text, search)
        else:
            every, runs, hint, recent = self._known_runs(text)
            base = None
        runs = self._filter_kinds(every, runs, pick)
        flt = self.kinds.value
        if flt and not runs and every:
            hint = f"No {_label_of(flt)} run here: choose All above. " + hint
        opts = {self._label(r, base): r for r in runs}
        self.list.options = opts
        self.list.html = self._rows_html(runs, set(recent), base, hint)
        keep = pick or (self.selected if self.selected in opts.values() else None)
        # always a selection (the top run) when there is one
        keep = keep or next(iter(opts.values()), None)
        self._busy = True
        try:
            self.list.value = keep or ""
        finally:
            self._busy = False
        self._select(keep or "", hint)

    def _filter_kinds(self, every, runs, pick):
        """The data-type filters for the runs in the list (`every`: the list before
        the text filter, so the filters stay put while typing; the counts are of `runs`,
        the text's matches); returns the runs of the data type chosen (a run typed in
        full is kept)."""
        kinds = {r: self.kind(r) for r in dict.fromkeys([*every, *runs])}
        flt = self.kinds.value
        present = [k for k in models.MODELS if k in kinds.values()]
        if flt and flt not in present:
            present.append(flt)
        counts = {k: sum(kinds[r] == k for r in runs) for k in present}
        opts = {f"All · {len(runs)}": ""}
        opts.update({f"{_label_of(k)} · {counts[k]}": k for k in present})
        self._busy = True
        try:
            if opts != self.kinds.options:
                self.kinds.options = opts
            if flt not in opts.values():
                self.kinds.value = flt = ""
            self.kinds.visible = bool(every)
        finally:
            self._busy = False
        self._kinds = kinds
        return [r for r in runs if not flt or kinds[r] == flt or r == pick]

    def counts(self):
        """{data type key ("" = All): runs} as the filters show them."""
        out = {}
        for label, k in self.kinds.options.items():
            out[k] = int(label.rsplit("· ", 1)[1])
        return out

    def _rows_html(self, runs, recent, base, hint):
        if not runs:
            return f'<div class="empty">{html.escape(hint or "No runs.")}</div>'
        out, section = [], None
        roots = ", ".join(config.get("runs_root") or [])
        for i, r in enumerate(runs):
            if i == MAX_ROWS:
                out.append(f'<div class="more">{len(runs) - MAX_ROWS} more: type to narrow '
                           'the list, or choose a data type above.</div>')
                break
            sec = ("Recent" if r in recent else "The demo's runs" if public.ACTIVE else
                   f"In {base}" if base else f"Under {roots}" if roots else "Runs")
            if sec != section and (recent or base is None):
                out.append(f'<div class="sec">{html.escape(sec)}</div>')
            section = sec
            out.append(self._row_html(r, base, r in recent))
        return "".join(out)

    def _row_html(self, run, base, recent):
        key = self._kinds.get(run, "")
        label = self._label(run, base)
        name = _name(run, key)
        # (a name that is not the folder's, e.g. a radar's date: the folder shows the
        # run's own, so runs of one date stay apart)
        own = name != os.path.basename(run.rstrip("/\\"))
        if label != run:
            folder = label + "/" if own else (
                label.rsplit("/", 1)[0] + "/" if "/" in label else "./")
        else:
            folder = run.rstrip("/\\") + os.sep if own else \
                os.path.dirname(run.rstrip("/\\")) + os.sep
        if label == run:  # (outside runs_root: the home folder as ~)
            home = os.path.expanduser("~").rstrip(os.sep) + os.sep
            folder = "~" + os.sep + folder[len(home):] if folder.startswith(home) else folder
        if public.ACTIVE:  # (the server's folders mean nothing to a visitor)
            folder = ""
        e = html.escape
        star = '<span class="star">recent</span>' if recent else ""
        tip = "" if public.ACTIVE else f' title="{e(run)}"'
        return (f'<div class="row" data-path="{e(run)}"{tip}>'
                f'<span class="badge" style="--c:{badge_color(key)}">{e(_label_of(key))}'
                f'</span><span class="name">{e(name)}{star}</span>'
                f'<span class="sum">{e(_summary(run, key))}</span>'
                f'<span class="dir"><bdi>{e(folder)}</bdi></span></div>')

    def _known_runs(self, text):
        """(every run in the list, those matching `text`, the hint, the recent ones)."""
        # (compared as normalized paths: a/b and a\\b are one run on Windows)
        skip = {_norm(p) for p in [self.current, *(self.exclude() if self.exclude else ())]
                if p}
        recent = [p for p in registry.recent_runs() if _norm(p) not in skip]
        seen = {_norm(p) for p in recent}
        every = recent + [r for r in self._known if _norm(r) not in seen | skip]
        words = text.lower().split()
        runs = [r for r in every if all(w in r.lower() for w in words)]
        roots = config.get("runs_root")
        if public.ACTIVE:
            hint = ("The runs in this demo. Install atmo3d to open your own: "
                    "CM1, WoFS and radar.")
        elif not roots:
            hint = ('Recent runs. Set “Where your runs live” in ⚙ Settings to list all '
                    'your runs here, or paste a folder above.')
        else:
            n = len(self._known)
            more = " (stopped searching; paste a folder to look further)" * (not self._complete)
            hint = (f'{n} run{"s" * (n != 1)} under {", ".join(roots)}{more}. '
                    'Type to search, or paste a folder.')
        if words and not runs:
            hint = f'No run matches “{text}”. ' + hint
        return every, runs, hint, recent

    def _folder_runs(self, text, search=False):
        """Runs under a typed folder, looked for once the text ends in "/" (or search:
        Enter was pressed); a run typed in full is picked as it is; a partly typed name
        filters the runs found in its folder (if that was looked in).  Shared folders
        are never searched.  Returns (every run found, those listed, the hint, the run
        to select, the folder)."""
        p = os.path.normpath(config.expand(text))  # (a/b\\c on Windows: one form)
        looking = (search or text.endswith(SEPS)) and os.path.isdir(p)
        pick = None
        if looking:
            base, part = p, ""
        else:
            # (a folder is only looked at when it is not a shared one)
            if not os.path.isdir(p) or config.searchable(p):
                pick = p if registry.is_run(p, self.model.value) else None
            base, part = os.path.dirname(p), ("" if pick else os.path.basename(p).lower())
        if not os.path.isdir(base):
            return [], [], "No such folder.", None, base
        alone = [pick] if pick else []
        if not (looking or base in self._under):
            where = p if os.path.isdir(p) else base
            hint = (f"End the path with / (or press Enter) to look for runs in {where}."
                    if config.searchable(where) else _shared(where))
            return alone, alone, hint, pick, base
        if not config.searchable(base):
            return alone, alone, _shared(base), pick, base
        every, complete = self._runs_under(base)
        runs = [r for r in every
                if not part or os.path.relpath(r, base).replace(os.sep, "/").lower()
                .startswith(part)]
        if pick and pick not in runs:
            runs = [pick] + runs
        n = len(runs)
        more = " (stopped searching)" * (not complete)
        hint = (f'{n} run{"s" * (n != 1)} in {base}{more}' if n else
                f'No {self._what()} in {base} or the folders below it.')
        return list(every) + [r for r in alone if r not in every], runs, hint, pick, base

    # ------------------------------------------------------------------ pick
    def _on_list(self, ev):
        if not self._busy:
            self._select(ev.new or "")

    def _on_opened(self, ev):
        """A double click or Enter in the list: open that run."""
        path = (ev.new or [""])[0]
        if path:
            if path != self.selected:
                self._select(path)
            self._open()

    def _select(self, path, hint=None):
        self.selected = path
        key = self.model.value
        n = registry.count_files(path, key) if path else 0
        if hint is not None:
            self._hint = hint
        if n:
            m = models.get(key) or models.detect(path)
            more = models.summary(path, key)
            shown = os.path.basename(path.rstrip("/\\")) if public.ACTIVE else path
            line = (f'<span style="color:#4ade80">✓</span> <b>{shown}</b> · {m.label} · '
                    + (f'{more} · ' if more else '') + f'{n} output times')
        else:
            line = self._hint
        self.msg.object = f'<div class="cv-hint" style="line-height:1.5">{line}</div>'
        self.open.disabled = n == 0

    def _what(self):
        m = models.get(self.model.value)
        return f"{m.label} output" if m else "model output"

    def _on_enter(self):
        """Enter: open the chosen run, else look for runs in the typed folder."""
        text = (self.query.value_input or "").strip()
        p = config.expand(text) if _is_path(text) else ""
        unsearched = (p and p != self.selected and os.path.isdir(p)
                      and p not in self._under)
        if self.selected and not self.open.disabled and not unsearched:
            self._open()
        elif p:
            self._refresh(search=True)

    def _open(self):
        if self.selected and not self.open.disabled:
            key = self.model.value
            if models.get(key):  # (read it with that model, in every session)
                registry.choose(self.selected, key)
            if self.on_open is not None:
                self.on_open(self.selected)
            else:
                self.go.value = json.dumps([self.selected, key])

    # ------------------------------------------------------------------ sources
    def _show_source(self, label, build):
        """A registered source's panel in the list's place."""
        got = self._built.get(label)
        if got is None:
            got = self._built[label] = build(self._source_done, self._source_back)
        self._other.objects = [got]
        self._main.visible, self._other.visible = False, True

    def _source_back(self):
        self._main.visible, self._other.visible = True, False

    def _source_done(self, path):
        """A source fetched a run into `path`: open it as if it were picked."""
        self._source_back()
        self._select(path)
        if self.open.disabled:  # (nothing atmo3d reads there: say so)
            self.msg.object = (f'<div class="cv-hint" style="color:#f87171">No run atmo3d '
                               f'reads in {path}</div>')
            return
        self._open()

    def clear(self):
        """An empty box (after a pick), and the list of runs again."""
        self.query.value = self.query.value_input = ""
        self._refresh()
