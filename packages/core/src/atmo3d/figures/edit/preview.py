"""The preview of a figure document: the picture, where everything in it is,
and where its panels can be dropped.  Used by api/studio.py."""

import io
import struct
import traceback
from dataclasses import dataclass

from .. import draw as figdraw, spec as fg
from ..click import end_boxes, panel_boxes, part_boxes, place_map, watch_parts, watch_tight
from ..draw.base import _cell
from . import docedit as de


def preview_doc(doc, dpi):
    """The document to draw for a preview at dpi: a 3D scene's picture at that resolution."""
    return fg.doc_scene_dpi(doc, dpi)


def preview_dpi(doc):
    """Sharp at the page's size, and on screen at 96 px per inch when actual size."""
    return min(float((doc.get("export") or {}).get("dpi", 250)),
               max(1100.0 / max(float(doc["size"][0]), 0.5), 192.0))


@dataclass
class Picture:
    """A preview drawn: the PNG, its (width, height) in pixels and dpi, and where its panels
    (click.panel_boxes), their axes (place_map), the other parts (part_boxes) and the ends of axes
    and colorbars (end_boxes) are."""
    png: bytes
    size: tuple
    dpi: float
    boxes: dict
    place: dict
    parts: list
    fig: object
    ends: list


def picture(doc, data, draft=False, cancelled=lambda: False):
    """The Picture of doc from its arrays (FigureData.panel_data); None once cancelled()."""
    dpi = preview_dpi(doc)
    if draft:
        dpi = min(dpi, 96)
    fig = figdraw.draw(preview_doc(doc, dpi), data)
    if cancelled():
        return None
    watch_tight(fig)
    watch_parts(fig)
    buf = io.BytesIO()
    figdraw.save(doc, fig, buf, format="png", pil_kwargs={"compress_level": 1},
                 **fg.save_kw(doc, dpi))
    if cancelled():
        return None
    raw = buf.getvalue()
    wh = struct.unpack(">II", raw[16:24])  # the PNG header's width and height
    try:
        parts = part_boxes(fig, doc, wh, dpi)
    except Exception:  # noqa: BLE001  (no parts to click: the panels still are)
        traceback.print_exc()
        parts = []
    return Picture(raw, wh, dpi, panel_boxes(fig, doc, wh, dpi), place_map(fig, doc, wh, dpi),
                   parts, fig, end_boxes(fig, wh))


def layout(doc):
    return (de.grid_shape(doc), tuple((p["id"], p["kind"], _cell(p)) for p in doc["panels"]))


def guides(doc, boxes, resize=False):
    """Prefer measured axes over estimates. Split spans for resizing. Empty cells between
    panels use the gap between their neighbours, including on a tightly cropped image."""
    rows, cols = de.grid_shape(doc)
    grid = doc.get("grid") or {}
    widths = grid.get("widths") or [1] * cols
    heights = grid.get("heights") or [1] * rows

    def split(start, end, weights, k):
        unit = (end - start) / sum(weights)
        edge = start + unit * sum(weights[:k])
        return [edge, edge + unit * weights[k]]

    cells, panels = {}, {}
    for p in doc["panels"]:
        if p["id"] not in boxes:
            continue
        l, r, t, b = boxes[p["id"]]
        i, j, h, w = _cell(p)
        panels[i, j] = [l, r, t, b]
        for y in range(h):
            for x in range(w):
                cells[i + y, j + x] = (split(l, r, widths[j:j + w], x) +
                                       split(t, b, heights[i:i + h], y))

    def interval(i, j, vertical):
        n, k, offset = (rows, i, 2) if vertical else (cols, j, 0)
        line = {a if vertical else b: box[offset:offset+2] for (a, b), box in cells.items()
                if (b == j if vertical else a == i)}
        left = max((v for v in line if v < k), default=-1)
        right = min((v for v in line if v > k), default=n)
        start = line[left][1] if left >= 0 else 0
        end = line[right][0] if right < n else 1
        weights = heights if vertical else widths
        return split(start, end, weights[left + 1:right], k - left - 1)

    result = dict(cells if resize else panels)
    undrawn = [_cell(p)[:2] for p in doc["panels"] if p["id"] not in boxes]  # (nothing in it yet)
    for i, j in [*de.free_cells(doc), *undrawn]:
        result[i, j] = interval(i, j, False) + interval(i, j, True)
    return result
