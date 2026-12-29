"""The ends of axes and colorbars, typed over in the Figures Studio's picture: which there are, and
the settings each is.  The settings are the inspector's own rows, written as it writes them."""
from typing import Literal

from pydantic import BaseModel, FiniteFloat

from ..figures import schema as S
from ..figures.schema import where as W
from ..figures.schema.where import Where
from ..figures.edit import docedit as de
from .inspector import At, Offers, Setting, _has_bar, bar_place

# {(kind, axis): the rows at its left or bottom end and at its other end}.  A plan view's are its
# area's (_area); a section's bottom is the ground, and its x the length of its line.
ROWS = {(kind, axis): tuple(name and f"look.{block}.{name}" for name in names) for kind, axis, block, names in (
    ("xsec", "y", "xsec", ("", "ztop")),
    ("th", "x", "ts", ("tmin", "tmax")), ("th", "y", "ts", ("zmin", "zmax")),
    ("line", "x", "ts", ("tmin", "tmax")), ("line", "y", "ts", ("ymin", "ymax")),
    ("sounding", "x", "skewt", ("tmin", "tmax")), ("sounding", "y", "skewt", ("pmax", "pmin")),
    ("profile", "x", "prof", ("xmin", "xmax")), ("profile", "y", "prof", ("zmin", "zmax")),
    ("joint", "x", "joint", ("xmin", "xmax")), ("joint", "y", "joint", ("ymin", "ymax")),
    ("azim", "x", "azim", ("rmin", "rmax")), ("azim", "y", "azim", ("zmin", "zmax")),
    ("azim", "bar", "azim", ("vmin", "vmax")))}
MODE, HALF, BOX = "look.domain.mode", "look.domain.half", "look.domain.box"


def _look(doc, row, where):
    return W.value(doc, S.BY_KEY[row], where)


def _dist(doc, where, axis):
    """A distribution's: its values run up the panel in a box plot that is not horizontal."""
    plot = _look(doc, "look.dist.plot", where)
    values = ("look.dist.xmin", "look.dist.xmax")
    if plot in ("box", "violin"):
        return values if (axis == "x") == (_look(doc, "look.dist.horizontal", where) is True) else ("", "")
    tag = "~ecdf" if plot == "ecdf" else ""
    return values if axis == "x" else (f"look.dist.ymin{tag}", f"look.dist.ymax{tag}")


def _place(doc, pid, axis, alike=False):
    """(where an end of panel pid's axis is set, its two rows ("": not one that can be), whether that
    is in every panel of the kind).  alike: all of them show the same range."""
    kind = de.panel_by_id(doc, pid)["kind"]
    if axis == "bar" and (kind, axis) not in ROWS:
        if not _has_bar(doc, pid):  # (parcels': coloured by settings of their own)
            return None, ("", ""), False
        w = bar_place(doc, pid)
        type_ = W.layer_type(W.layer_at(doc, w))
        rows = [S.row_for(f"layer.{k}", type_) for k in ("vmin", "vmax")]
        return w, tuple(r.id if r else "" for r in rows), False
    w = Where("panel", kind, pid)
    rows = (HALF, HALF) if kind == "plan" else _dist(doc, w, axis) if kind == "dist" else \
        ROWS.get((kind, axis), ("", ""))
    # (shared limits are the widest of the panels': one alone could not narrow them; and with numbers
    # on the outer panels only, those speak for the others while all are alike)
    top = Where("kind", kind)
    every = len(de.panels_of(doc, kind)) > 1 and axis != "bar" and (
        _look(doc, "look.axes.share", top) in (axis, "both")
        or alike and _look(doc, "look.axes.ticklabels", top) == "outer")
    if every or any(r and not S.BY_KEY[r].at("panel") for r in rows):
        return top, rows, True
    return w, rows, False


def _alike(doc, place, pid, axis):
    """Whether every panel of pid's kind drawn (place: click.place_map) shows the same range."""
    if axis == "bar":
        return False
    shown = [place[p["id"]][4 if axis == "x" else 5] for p in de.panels_of(doc, de.panel_by_id(doc, pid)["kind"])
             if p["id"] in place]
    return len({tuple(round(v, 6) for v in lim) for lim in shown}) == 1


def limits(studio, doc, ends, place):
    """The ends drawn (click.end_boxes) that can be typed over, each with what it reaches."""
    offers, out, places = Offers(studio, doc), [], {}
    for e in ends:
        key = e["panel"], e["axis"]
        if key not in places:
            alike = _alike(doc, place, *key)
            places[key] = *_place(doc, *key, alike), alike
        w, rows, every, alike = places[key]
        row = S.BY_KEY.get(rows[e["end"]])
        if row is None or not S.offered(row, doc, w, offers.ctx):
            continue
        said = ["Changes every panel of this kind"] * every
        if rows[0] == HALF and _look(doc, MODE, w) == "storm":
            said.append("Sets the half-width: the map stays centred on what it follows")
        out.append(dict(e, alike=alike, note=". ".join(said)))
    return out


class Limit(BaseModel):
    """One end of an axis or a colorbar, typed over in the preview of time `frame`."""
    action: Literal["limit"]
    panel: int
    axis: Literal["x", "y", "bar"]
    end: Literal[0, 1]
    value: FiniteFloat
    frame: int | None = None

    def apply(self, doc, studio):
        at, alike = studio.limit_of(self.panel, self.axis, self.end, self.frame)
        new = [self.value if n == self.end else v for n, v in enumerate(at)]
        if new[0] == new[1] or (new[0] < new[1]) != (at[0] < at[1]):
            raise ValueError("The minimum must be below the maximum.")
        w, rows, every = _place(doc, self.panel, self.axis, alike)
        changes = self._area(doc, studio, w, at) if rows[0] == HALF else {rows[self.end]: self.value}
        for row, v in changes.items():
            if S.BY_KEY[row].control.kind == "text":
                v = f"{v:.10g}"
            Setting(action="set", at=At(**vars(w)), row=row, value=v).apply(doc, studio)
            for p in de.panels_of(doc, w.kind) if every else ():  # (none keeps one of its own)
                W.take_back(doc, S.BY_KEY[row], Where("panel", w.kind, p["id"]))

    def _area(self, doc, studio, w, at):
        """A plan view's: its half-width while it follows something, else its box in grid km."""
        if _look(doc, MODE, w) == "storm":
            half = (self.value - sum(at) / 2) * (1 if self.end else -1)
            if half <= 0:
                raise ValueError("This map stays centred on what it follows: type a value on this side of its centre.")
            return {HALF: round(half, 4)}
        box = list(studio.shown[self.panel])
        k = 0 if self.axis == "x" else 1
        box[2 * k + self.end] = self.value + studio.origins[self.panel][k]
        return {MODE: "box", BOX: ", ".join(f"{v:.8g}" for v in box)}
