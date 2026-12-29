"""Tools a data type adds to the browser app (v3), described as data: the page draws them.

A data type's register() adds a Tool (a button on Explore's rail whose card the inspector
shows) or a Source (a button under "Get data" in the dataset browser):

    from atmo3d.core import tools
    tools.register(tools.Tool("sweeps", "Radar sweeps", show, act, needs="native_polar"))

show(...) returns blocks, a list of dicts, each one of

    dict(text="...", tone="warn")                      a line (tone optional: "warn")
    dict(title="...", rows=[[name, value], ...])       names and values
    dict(columns=[...], table=[[...], ...], picked=3,  a table; with levels, a click on a
         levels=[0, 1, ...])                           row puts the map's fill on its level
    dict(x="m/s", y="km", line=[xs, ys],               a plot: a line, and labelled points
         points=[xs, ys, labels])
    dict(hodograph=[us, vs, zs])                       a hodograph: ground-relative u, v (m/s) at heights (km)
    dict(form=[dict(key=, label=, value=, kind="number" | "text" | "date" | "choice",
                    min=, max=, step=, choices=[[value, label], ...])],
         actions=[[action, label], ...])               inputs (may be []), and buttons

Values are plain JSON (None for a missing number).  A press calls act(..., action, values)
with the form's values; it returns a dict with any of

    message   a line said under the card
    open      the path of a run to open
    follow    True: go to its new outputs as they come
    next      values for act to be called again at once (a long job in steps, which Cancel
              stops between or, through core.run.check_cancelled, inside), with done, total

ValueError and OSError reach the page as their text.
"""
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class Tool:
    key: str  # letters, digits and "-"
    label: str
    # show(run, F, view): view holds t, field, mode and level (Fields.plane's), x and y (the
    # map point last clicked, or None) and values (the forms' present values, by key)
    show: Callable
    act: Optional[Callable] = None  # act(run, action, values)
    needs: Optional[str] = None  # a capability (core.capabilities.CAPS) the run must have
    shown: Optional[Callable] = None  # and a further condition, f(run) -> bool
    click: str = ""  # what a map click does while the tool is open ("": nothing)
    icon: str = "M4 4H20V20H4ZM8 12H16M12 8V16"  # an SVG path, 24 by 24

    def offered(self, run):
        return (self.needs is None or run.can(self.needs)) and \
            (self.shown is None or bool(self.shown(run)))


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    tip: str
    show: Callable  # show(values)
    act: Callable  # act(action, values)


_TOOLS, _SOURCES = {}, {}


def register(item):
    """Add a Tool or a Source (a key registered again replaces the old entry)."""
    (_SOURCES if isinstance(item, Source) else _TOOLS)[item.key] = item
    return item


def _loaded(table):
    from . import models
    models.load()
    return table


def for_run(run):
    return [t for t in _loaded(_TOOLS).values() if t.offered(run)]


def sources():
    return list(_loaded(_SOURCES).values())
