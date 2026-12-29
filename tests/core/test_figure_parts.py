"""A click on a part of the preview (a title,
an axis label, a panel label, a legend, a colorbar) opens its setting.  The parts map
(click.part_boxes, from where the drawing put each) and what each part opens (edit/clicked.py)."""
import io
import struct

import matplotlib

from atmo3d.figures.click import Part, part_boxes, watch_parts, watch_tight
from atmo3d.figures.schema.where import Where
from atmo3d.figures.edit import clicked

matplotlib.use("Agg")


# ------------------------------------------------------------------ the parts map
def _drawn(watch=True):
    """A plain figure of two panels as the drawing marks them (draw/: _cv_axes, _cv_tags, a block
    legend, a shared colorbar), saved trimmed at another dpi than its own, as the preview is."""
    import matplotlib.pyplot as plt
    import numpy as np
    from atmo3d.figures.draw.base import _anchored
    from atmo3d.figures.draw.layers import note_bar
    fig, axs = plt.subplots(1, 2, figsize=(6, 3))
    for i, ax in enumerate(axs):
        m = ax.pcolormesh(np.arange(25.0).reshape(5, 5))
        ax.plot([0, 4], [0, 4], label="a")
        ax.set_title(f"T{i}")
        ax.set_xlabel("x (km)")
        ax.set_ylabel("y (km)")
        ax.__dict__.setdefault("_cv_tags", []).append(("letters", _anchored(ax, "(a)", {}, 10)))
    axs[0].legend()._cv_block = True
    c = fig.colorbar(m, ax=list(axs), location="bottom", shrink=0.8)
    note_bar(fig, c.ax, [0, 1], "shared")
    fig.suptitle("A figure")
    fig._cv_axes = {0: axs[0], 1: axs[1]}
    watch_tight(fig)
    if watch:
        watch_parts(fig)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=80, bbox_inches="tight", pad_inches=0.05)
    wh = struct.unpack(">II", buf.getvalue()[16:24])
    return fig, axs, wh


def _centre(fig, art, wh):
    """Where artist art's middle is in the image saved (fractions from the upper left)."""
    e = art.get_window_extent()  # (at the figure's own dpi, after the save: so its share)
    f, tb = fig.dpi, fig._cv_tight
    x0, y1 = tb.x0 - 0.05, tb.y1 + 0.05
    return (((e.x0 + e.x1) / 2 / f - x0) / (wh[0] / 80),
            (y1 - (e.y0 + e.y1) / 2 / f) / (wh[1] / 80))


def _at(parts, fx, fy):
    """(part, panel) of the parts holding a point of the image, smallest first."""
    return [(q.part, q.panel) for q in parts
            if q.box[0] <= fx <= q.box[1] and q.box[2] <= fy <= q.box[3]]


def test_the_parts_map_holds_each_drawn_part():
    fig, axs, wh = _drawn()
    parts = part_boxes(fig, {}, wh, 80)
    got = {(q.part, q.panel) for q in parts}
    assert {("title", 0), ("title", 1), ("xlabel", 0), ("ylabel", 1), ("letters", 0),
            ("legend", 0), ("suptitle", None), ("colorbar", 0)} <= got
    bar = next(q for q in parts if q.part == "colorbar")
    assert bar.panels == (0, 1) and bar.mode == "shared"
    areas = [(q.box[1] - q.box[0]) * (q.box[3] - q.box[2]) for q in parts]
    assert areas == sorted(areas)  # (small first: they win over what holds them)
    for ax, k in zip(axs, (0, 1)):  # (a click on a title's middle is on it)
        assert _at(parts, *_centre(fig, ax.title, wh))[0] == ("title", k)
    assert not _at(parts, 0.5, 0.55)  # (inside a panel: no part, the panel is picked)


def test_no_parts_unless_watched():
    fig, _, wh = _drawn(watch=False)
    assert part_boxes(fig, {}, wh, 80) == []


# ------------------------------------------------------------------ what a part opens
def _box():
    return (0.0, 1.0, 0.0, 1.0)


def test_a_panels_own_legend_and_colorbar_are_its_kinds():
    doc = {"version": 3, "panels": [{"id": 0, "kind": "line", "cell": [0, 0]},
                                    {"id": 1, "kind": "joint", "cell": [0, 1]}]}
    t = clicked.target(doc, Part(_box(), 0, "own legend"))
    assert t.row.key == "look.ts.legend" and t.where == Where("panel", "line", 0)
    t = clicked.target(doc, Part(_box(), 1, "own colorbar", (1,), "own"))
    assert t.row.key == "look.joint.cbar_label" and t.where == Where("panel", "joint", 1)
    t = clicked.target(doc, Part(_box(), None, "suptitle"))
    assert t.row.key == "suptitle" and t.where.level == "figure"
    assert clicked.target(doc, Part(_box(), 7, "title")) is None  # (a panel gone)
