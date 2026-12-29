"""The edits the browser sends the Figures service (studio.Studio), each on a copy of the document, and
what it opens a figure from.  An edit that cannot be done raises ValueError with why.

`apply(doc, studio)` changes the document in place; `studio` is what it is drawn from and where: its
runs, the last preview's places and times.  Every rule of an edit is figures/edit's."""

import math
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, Field, FiniteFloat

from ..figures import spec as fg
from ..figures.batch import file_name
from ..figures.click import axis_digits, dragged_box, dragged_to, moved_annotation, Part, to_data
from ..figures.draw.base import _cell
from ..figures.draw.marks import FRONTS
from ..figures.draw.v2 import LEGEND_OPTS
from ..figures.edit import docedit as de, filling, starting
from . import doing
from .inspector import Back, Do, Layers, Setting
from .limits import Limit
from .sending import SceneNow
from .transfer import StormTrack

CORNERS = ("upper left", "upper right", "lower left", "lower right")
Point = tuple[FiniteFloat, FiniteFloat]  # (fractions of the preview, from its upper left)
Share = Annotated[FiniteFloat, Field(gt=0)]


def _panel(doc, pid):
    p = de.panel_by_id(doc, pid)
    if p is None:
        raise ValueError("That panel is no longer in the figure.")
    return p


class Place(BaseModel):
    """A panel to another cell; onto a panel of its own shape: they swap."""
    action: Literal["place"]
    panel: int
    row: int
    col: int

    def apply(self, doc, studio):
        _, _, h, w = _cell(_panel(doc, self.panel))
        why = de.place_panel(doc, self.panel, (self.row, self.col, h, w))
        if why:
            raise ValueError(why)


class Shares(BaseModel):
    """The columns' or rows' shares of the figure (none: equal)."""
    action: Literal["shares"]
    key: Literal["widths", "heights"]
    values: list[Share] | None = None

    def apply(self, doc, studio):
        why = de.set_shares(doc, self.key, self.values)
        if why:
            raise ValueError(why)


class Key(BaseModel):
    """A legend or a zoom inset to a corner, or the figure's colorbars to a side."""
    action: Literal["key"]
    part: Literal["legend", "own legend", "figure legend", "colorbar", "inset"]
    panel: int | None = None
    inset: int | None = None
    location: Literal["upper left", "upper right", "lower left", "lower right",
                      "left", "right", "top", "bottom"]

    def apply(self, doc, studio):
        if (self.location in CORNERS) == (self.part == "colorbar"):
            raise ValueError("A colorbar goes to a side, a legend or an inset to a corner.")
        if self.part == "inset":
            ins = de.inset_by_id(_panel(doc, self.panel), self.inset or 0)
            if ins is None:
                raise ValueError("That inset is no longer in the figure.")
            ins["loc"] = self.location
            return
        if self.part == "own legend" and _panel(doc, self.panel)["kind"] not in LEGEND_OPTS:
            raise ValueError("This panel's legend is placed by its own settings.")
        filling.position_key(doc, Part((), self.panel, self.part), self.location)


class Title(BaseModel):
    """A panel's title, or (no panel) the figure's."""
    action: Literal["title"]
    panel: int | None = None
    text: str = Field(max_length=1000)

    def apply(self, doc, studio):
        if self.panel is None:
            doc["suptitle"] = self.text
        else:
            _panel(doc, self.panel)["title"] = self.text


Kind = Literal[starting.ADDABLE]


class Split(BaseModel):
    """A panel into two halves: itself and a copy, linked to the same shared layers."""
    action: Literal["split"]
    panel: int
    way: Literal["across", "down"]
    taller: ClassVar = False  # (the halves share the panel's place: the figure keeps its size)

    def apply(self, doc, studio):
        _panel(doc, self.panel)
        studio.pick = de.split_panel(doc, self.panel, self.way == "across")["id"]


class Merge(BaseModel):
    """A panel over what is beside it: empty cells, or panels, which go."""
    action: Literal["merge"]
    panel: int
    side: Literal["left", "right", "above", "below"]
    taller: ClassVar = False

    def apply(self, doc, studio):
        _panel(doc, self.panel)
        why = de.merge_panel(doc, self.panel, self.side)
        if why:
            raise ValueError(why)
        studio.pick = self.panel


class Add(BaseModel):
    """A new panel: in an empty cell, a new row or column, or (at: none) the first cell free."""
    action: Literal["add"]
    kind: Kind
    at: tuple[int, int] | Literal["row", "col"] | None = None

    def apply(self, doc, studio):
        make = studio.maker(doc, self.kind)
        if isinstance(self.at, tuple):
            if self.at not in de.free_cells(doc):
                raise ValueError("That cell is not empty.")
            p = starting.beside(doc, self.kind, self.at, make)
        else:
            p = make(doc, _free(doc, self.at))
        studio.pick = p["id"]


def _free(doc, grow=None):
    """de.next_cell, on a grid no larger than its settings allow."""
    if grow or not de.free_cells(doc):
        rows, cols = de.grid_shape(doc)
        if (cols if grow == "col" or grow is None and rows == 1 else rows) >= de.MOST_LINES:
            raise ValueError(f"A grid has at most {de.MOST_LINES} rows and {de.MOST_LINES} columns.")
    return de.next_cell(doc, grow)


class PanelDo(BaseModel):
    """A panel copied to the next free cell, removed, or made another kind."""
    action: Literal["panel"]
    panel: int
    how: Literal["copy", "remove", "kind"]
    kind: Kind | None = None

    def apply(self, doc, studio):
        p = _panel(doc, self.panel)
        if self.how == "copy":
            studio.pick = de.copy_panel(doc, self.panel, _free(doc))["id"]
        elif self.how == "remove":
            if len(doc["panels"]) == 1:
                raise ValueError("A figure needs a panel: change this one's kind instead.")
            de.remove_panel(doc, self.panel)
        elif self.kind is None:
            raise ValueError("Choose a kind.")
        elif self.kind != p["kind"]:
            studio.pick = starting.replace(doc, self.panel, studio.maker(doc, self.kind))["id"]


class Aside(BaseModel):
    """The panels a smaller grid had no room for: back (the grid grows), or gone."""
    action: Literal["aside"]
    how: Literal["back", "forget"]

    def apply(self, doc, studio):
        (de.bring_back if self.how == "back" else de.forget_aside)(doc)


class Inset(BaseModel):
    """A zoom inset of the box dragged in the preview of time `frame`."""
    action: Literal["inset"]
    panel: int
    start: Point
    end: Point
    frame: int | None = None

    def apply(self, doc, studio):
        p = _panel(doc, self.panel)
        if p["kind"] not in de.INSET_KINDS:
            raise ValueError("Zoom insets are for plan views and cross-sections.")
        b = studio.place_of(self.panel, self.frame)
        a, c = (_within(b, at) for at in (self.start, self.end))
        if min(abs(a[0] - c[0]), abs(a[1] - c[1])) < de.SMALLEST_INSET:
            raise ValueError("Drag a larger box.")
        box, lims = dragged_box(b, a, c, studio.origins.get(self.panel, (0.0, 0.0)))
        ins = de.add_inset(doc, self.panel, box, lims, de.storm_centre(doc, p, studio.shown.get(self.panel)))
        studio.pick = -ins["id"]


class InsetDo(BaseModel):
    """An inset removed, or its layers its own or its panel's."""
    action: Literal["inset_do"]
    panel: int
    inset: int
    how: Literal["remove", "own", "shared"]

    def apply(self, doc, studio):
        if de.inset_by_id(_panel(doc, self.panel), self.inset) is None:
            raise ValueError("That inset is no longer in the figure.")
        if self.how == "remove":
            de.remove_inset(doc, self.panel, self.inset)
        else:
            de.own_inset_layers(doc, self.panel, self.inset, self.how == "own")


def _within(b, at):
    """A point of the preview as fractions (from the left, from the bottom) of panel box b, in it."""
    return (min(1.0, max(0.0, (at[0] - b[0]) / max(b[1] - b[0], 1e-9))),
            min(1.0, max(0.0, (b[3] - at[1]) / max(b[3] - b[2], 1e-9))))


class Mark(BaseModel):
    """An annotation dragged in the preview of time `frame`: all of it, one of its ends or points
    (p2), or a new point put before one (m2)."""
    action: Literal["mark"]
    index: int = Field(ge=0)
    panel: int
    grip: str = Field(pattern=r"^(all|[12]|[pm]\d{1,3})$")
    start: Point
    end: Point
    frame: int | None = None

    def apply(self, doc, studio):
        anns = doc.get("annotations") or []
        b = studio.place_of(self.panel, self.frame)
        if self.index >= len(anns):
            raise ValueError("That annotation is no longer in the figure.")
        at = ((self.start[0] - b[0]) / max(b[1] - b[0], 1e-9),
              (b[3] - self.start[1]) / max(b[3] - b[2], 1e-9))
        a = anns[self.index]
        a.update(moved_annotation(a, b, at, dragged_to(b, *at, self.start, self.end), self.grip,
                                  (axis_digits(b[4]), axis_digits(b[5]))))


class Draw(BaseModel):
    """A new annotation, drawn in the preview of time `frame` through points of the picture.  A front
    shows from the time it is drawn at; another mark at every time."""
    action: Literal["draw"]
    kind: Literal["text", "marker", "arrow", "line", "vline", "hline", "box", "circle", "ellipse", "curve", "front",
                  "polygon"]
    front: Literal[tuple(FRONTS)] = "cold"
    panel: int
    points: list[Point] = Field(min_length=1, max_length=300)
    frame: int | None = None

    def apply(self, doc, studio):
        _panel(doc, self.panel)
        b = studio.place_of(self.panel, self.frame)
        fractions = tuple(b[4:]) == ((0.0, 1.0), (0.0, 1.0), None)
        digits = (4, 4) if fractions else (axis_digits(b[4]), axis_digits(b[5]))
        at = [_within(b, p) for p in self.points]
        pts = [[round(v, n) for v, n in zip(p if fractions else to_data(b, *p), digits)] for p in at]
        if len(pts) < dict(text=1, marker=1, vline=1, hline=1, polygon=3).get(self.kind, 2):
            raise ValueError("Draw more points.")
        (x, y), (x2, y2) = pts[0], pts[-1]
        a = dict(kind=self.kind, panel=self.panel, coords="axes" if fractions else "data", color="#000000", lw=1.5,
                 outline=True)
        if self.kind in ("curve", "front", "polygon"):
            a["pts"] = pts
        elif self.kind == "circle":
            a.update(x=x, y=y, r=round(math.hypot(x2 - x, y2 - y), max(digits)))
        else:
            a.update(x=x, y=y, x2=x2, y2=y2)
        if self.kind in ("text", "marker", "arrow"):
            a.update(text="A" if self.kind == "text" else "", size=8.0 if self.kind == "marker" else 12.0)
        elif self.kind in ("vline", "hline"):
            a["ls"] = "--"
        elif self.kind == "front":
            a.update(front=self.front, color="", size=9.0, lw=2.0)
            now = studio.time_of(self.panel, self.frame)
            if now is not None:
                a.update(show="hold", time_s=now)
        doc.setdefault("annotations", []).append(a)
        studio.pick_mark = len(doc["annotations"]) - 1


class MarkDo(BaseModel):
    """A mark removed, one of its points taken out, when it shows, or (again) a copy of it that is
    drawn at the preview's time and shown from there on instead of it."""
    action: Literal["mark_do"]
    index: int = Field(ge=0)
    how: Literal["remove", "point", "again", "all", "hold", "once", "end"]
    panel: int  # (whose time is meant)
    point: int = Field(0, ge=0)
    frame: int | None = None

    def apply(self, doc, studio):
        anns = doc.get("annotations") or []
        if self.index >= len(anns):
            raise ValueError("That annotation is no longer in the figure.")
        a = anns[self.index]
        if self.how == "remove":
            anns.pop(self.index)
            return
        studio.pick_mark = self.index
        if self.how == "point":
            pts = a.get("pts") or []
            if self.point >= len(pts) or len(pts) <= (3 if a["kind"] == "polygon" else 2):
                raise ValueError("It needs the points it has: remove the whole mark instead.")
            pts.pop(self.point)
            return
        if self.how == "all":
            a["show"] = "all"
            return
        now = studio.time_of(self.panel, self.frame)
        if now is None:
            raise ValueError("This panel shows every time, so a mark in it does too.")
        timed = a.get("show", "all") != "all" and a.get("time_s") is not None
        if self.how == "end":
            if not timed or a["show"] != "hold" or now < a["time_s"]:
                raise ValueError("Go to a time after it was drawn.")
            a["end_s"] = now
        elif self.how == "again":
            if not timed or abs(a["time_s"] - now) <= 1:
                raise ValueError("Go to another time than the one it was drawn at.")
            a.setdefault("of", max((b.get("of") or 0 for b in anns), default=0) + 1)
            new = dict(fg.plain_copy(a), time_s=now)
            new.pop("end_s", None)
            studio.pick_mark = self.index + 1
            anns.insert(studio.pick_mark, new)
        else:
            a["show"] = self.how
            if a.get("time_s") is None:
                a["time_s"] = now


class Style(BaseModel):
    """The figure's look: a preset's, one of your own, or (keep) this one saved by a name."""
    action: Literal["style"]
    name: str = Field(min_length=1, max_length=100)
    how: Literal["preset", "own", "keep"]
    replace: bool = False

    def apply(self, doc, studio):  # noqa: ARG002
        if self.how == "keep":
            if not self.replace and file_name(self.name) in fg.list_styles():
                raise ValueError(f"There is already a style called {file_name(self.name)}.")
            fg.save_style(doc, self.name)
            return
        if self.how == "preset" and self.name not in fg.STYLES:
            raise ValueError("No such style.")
        new = fg.doc_style(doc, fg.load_style(self.name) if self.how == "own" else self.name)
        doc.clear()
        doc.update(new)


class KeepTime(BaseModel):
    """The panels at the time the slider shows."""
    action: Literal["keep_time"]
    frame: int

    def apply(self, doc, studio):
        new = studio.at(self.frame)
        doc.clear()
        doc.update(new)


class Track(BaseModel):
    """A run's storm track as it is now, kept in the figure from here on: its file's, or (track)
    a storm of Explore's."""
    action: Literal["track"]
    run: str
    track: StormTrack | None = None

    def apply(self, doc, studio):
        entry = next((r for r in doc["runs"] if r["id"] == self.run), None)
        if entry is None:
            raise ValueError("That run is no longer in the figure.")
        if self.track is None:
            entry.pop("fixes", None)  # (_keep_tracks reads the file again)
        elif entry["path"] != studio.data.run.path:
            raise ValueError("Explore's tracks are of the run open there.")
        else:
            self.track.onto(studio.data.run, entry)


class Change(BaseModel):
    rev: int
    edit: Annotated[Place | Shares | Key | Title | Limit | Mark | Draw | MarkDo | Style | KeepTime | Setting | Back | Layers | Split | Merge | Add | PanelDo
                    | Aside | Inset | InsetDo | Track | Do | doing.Fill | doing.Values, Field(discriminator="action")]
    scene: SceneNow | None = None


class Cell(BaseModel):
    kind: Kind
    cell: tuple[int, int, int, int]  # (row, column, rows, columns)


class Layout(BaseModel):
    """A new figure's panels, and its rows' shares of the height."""
    panels: list[Cell] = Field(min_length=1, max_length=de.MOST_LINES ** 2)
    heights: list[Share] | None = None


class Opening(BaseModel):
    """What to open: a figure's or template's JSON, its file, a new one of a layout, or (none) an
    example of the open run at output t."""
    doc: dict | None = None
    path: str | None = None
    layout: Layout | None = None
    t: int = Field(0, ge=0)
    scene: SceneNow | None = None
