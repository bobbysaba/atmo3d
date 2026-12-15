"""Direct layout edits. All hit boxes are fractions of the saved preview, from top left."""

import panel as pn

from ..click import part_at
from ..draw.base import _cell
from . import docedit as de, nodes

MODES = {"Drag: move or swap panels": "arrange", "Drag: resize a panel": "resize",
         "Copy a panel setting": "copy_setting", "Drag: legend or colorbar": "keys"}
HINTS = {
    "arrange": "Drag a panel to a free cell or onto another panel of the same shape to swap. "
               "For exact placement use Layout.",
    "resize": "Drag from a panel to its new bottom-right cell. Its top-left cell stays fixed. "
              "To extend beyond the visible grid use Layout.",
    "copy_setting": "Choose a source and click destination panels, or use the list. "
                    "Apply changes only the selected setting.",
    "keys": "Drag a legend to a corner of its panel or figure. Drag a colorbar to the nearest "
            "side to move all bars using the figure setting. Local overrides stay in place."}
PROPERTIES = {"Title alignment": "look.axes.title_loc", "Bold title": "look.axes.title_bold",
              "Panel letter position": "look.letters.loc", "Show panel letters": "look.letters.on",
              "Time label position": "look.time_label.loc", "Show time": "look.time_label.on",
              "Show run name": "look.run_label.on"}
KEYS = ("legend", "own legend", "figure legend", "colorbar")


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
    for i, j in de.free_cells(doc):
        result[i, j] = interval(i, j, False) + interval(i, j, True)
    return result


class Canvas:
    def __init__(self, shell):
        self.shell = shell
        self.drawn = None
        self.boxes = {}
        self.source = pn.widgets.Select(name="Copy from", width=105)
        self.setting = pn.widgets.Select(name="Setting", options=PROPERTIES, width=175)
        self.targets = pn.widgets.MultiChoice(name="Apply to", width=230, height=68)
        self.apply = pn.widgets.Button(name="Apply", width=75, button_type="primary")
        self.apply.on_click(self.copy)
        self.source.param.watch(self._choices, "value")
        self.targets.param.watch(self._highlight, "value")
        self.controls = pn.FlexBox(self.source, self.setting, self.targets, self.apply,
                                   align_items="end", visible=False, sizing_mode="stretch_width",
                                   styles={"flex": "0 0 auto"})

    def _choices(self, *_):
        options = {k: v for k, v in self.source.options.items() if v != self.source.value}
        self.targets.value = [v for v in self.targets.value if v in options.values()]
        self.targets.options = options
        self._highlight()

    def _highlight(self, *_):
        self.apply.disabled = not self.targets.value
        if self.controls.visible:
            self.shell.image.marks = {str(i): self.boxes[i] for i in self.targets.value
                                      if i in self.boxes}

    def refresh(self):
        sh = self.shell
        mode = sh.placing.mode.value
        self.controls.visible = mode == "copy_setting"
        if self.controls.visible:
            self.source.options = {f"Panel {name}": i for i, name in nodes.letters(sh.doc).items()}
            self._choices()
        self.cells = {}
        zones = {}
        if mode in ("arrange", "resize", "keys") and self.drawn == layout(sh.doc):
            if mode in ("arrange", "resize"):
                self.cells = guides(sh.doc, self.boxes, mode == "resize")
                free = set(de.free_cells(sh.doc))
                zones = {str(n): [*box, f"Row {i+1}, column {j+1}", (i, j) not in free]
                         for n, ((i, j), box) in enumerate(self.cells.items())}
            elif mode == "keys":
                zones = {str(n): [*p.box, p.part, True] for n, p in enumerate(sh._parts)
                         if p.part in KEYS}
        sh.image.guides = zones

    def took(self, doc, boxes):
        self.drawn = layout(doc)
        self.boxes = {k: b for k, b in boxes.items() if k >= 0}
        if self.shell.placing.mode.value in HINTS:
            self.refresh()

    def copy(self, *_):
        sh = self.shell
        if not self.targets.value:
            return
        args = self.source.value, self.targets.value, self.setting.value
        try:
            changed = de.copy_property(sh.doc, *args, check=True)
        except ValueError as e:
            sh.say(str(e), True)
            return
        if changed:
            sh.edit(lambda d: de.copy_property(d, *args), sh.node)
        else:
            sh.say("Those panels already match.")

    def click(self, x, y):
        sh = self.shell
        pid = nodes.pick_at(self.boxes, x, y)
        if pid is None or self.drawn != layout(sh.doc):
            return
        if self.controls.visible:
            if pid != self.source.value:
                ids = self.targets.value
                self.targets.value = [i for i in ids if i != pid] if pid in ids else ids + [pid]
        else:
            sh.select(nodes.node_at(sh.doc, pid))

    def drag(self, mode, start, end):
        sh = self.shell
        if self.drawn != layout(sh.doc):
            sh.say("Redraw the figure before editing this layout.", True)
            return
        if mode == "keys":
            self.position(start, end)
            return
        pid = nodes.pick_at(self.boxes, *start)
        dest = nodes.pick_at(self.cells, *end)
        if mode == "copy_setting" or pid is None or dest is None:
            sh.say(HINTS[mode], True)
            return
        i, j, h, w = _cell(de.panel_by_id(sh.doc, pid))
        y, x = dest
        cell = (i, j, y-i+1, x-j+1) if mode == "resize" else (y, x, h, w)
        if cell == (i, j, h, w):
            return
        why = de.place_problem(sh.doc, pid, cell)
        if why:
            sh.say(why, True)
            return
        sh.edit(lambda d: de.place_panel(d, pid, cell), nodes.node_at(sh.doc, pid))

    def position(self, start, end):
        sh = self.shell
        part = part_at([p for p in sh._parts if p.part in KEYS], *start)
        if part is None:
            sh.say("Start on a legend or a figure-managed colorbar.", True)
            return
        if part.part == "own legend":
            from ..draw.v2 import LEGEND_OPTS
            if de.panel_by_id(sh.doc, part.panel)["kind"] not in LEGEND_OPTS:
                sh.say("Use this panel’s legend settings.", True)
                return
        boxes = [self.boxes[i] for i in part.panels if i in self.boxes]
        if part.part == "colorbar" and boxes:
            l, r = min(a[0] for a in boxes), max(a[1] for a in boxes)
            t, b = min(a[2] for a in boxes), max(a[3] for a in boxes)
        else:
            l, r, t, b = self.boxes.get(part.panel, (0, 1, 0, 1))
        x, y = end
        if part.part == "colorbar":
            distances = dict(left=x-l, right=r-x, top=y-t, bottom=b-y)
            loc = min(distances, key=distances.get)
        else:
            loc = ("upper" if y < (t+b)/2 else "lower") + (" left" if x < (l+r)/2 else " right")
        sh.edit(lambda d: de.position_key(d, part, loc), sh.node)
