"""Advisory checks on a disposable export render. No widgets or document edits."""

import io
from dataclasses import dataclass

from . import draw as figdraw, spec as fg
from .draw.layers import bar_fill


@dataclass(frozen=True)
class Finding:
    panel: int | None
    message: str
    setting: str | None
    other: int | None = None
    layer: int | None = None


def _labels(fig):
    """Visible layout text only. Contour labels and user artwork may overlap on purpose."""
    if fig._suptitle is not None:
        yield None, "figure title", "look.font.suptitle", fig._suptitle
    for pid, ax in fig._cv_axes.items():
        if not ax.get_visible():
            continue
        tags = {text: name for name, text in getattr(ax, "_cv_tags", [])}
        for title in (ax.title, ax._left_title, ax._right_title):
            if title not in tags:
                yield pid, "title", "look.font.title", title
        for text, name in tags.items():
            yield pid, name.replace("_", " "), f"look.{name}.size", text
        if ax.axison:
            yield from _axis_labels(ax, pid)
        if (legend := ax.get_legend()) is not None and legend.get_visible():
            for text in legend.get_texts():
                yield pid, "legend", "look.font.legend", text
    for ax, ids, _ in getattr(fig, "_cv_bars", []):
        if ax.get_visible() and ax.axison:
            yield from _axis_labels(ax, ids[0], True)


def _axis_labels(ax, pid, bar=False):
    for axis in (ax.xaxis, ax.yaxis):
        if not axis.get_visible():
            continue
        prefix = "colorbar " if bar else ""
        label_key = "look.colorbar.label_size" if bar else "look.font.label"
        yield pid, prefix + "label", label_key, axis.label
        # get_ticklabels also includes locator ticks outside the visible range.
        key = "look.colorbar.tick_size" if bar else "look.font.tick"
        yield pid, prefix + "tick", key, axis.offsetText
        for tick in axis._update_ticks():
            if tick.get_visible():
                yield pid, prefix + "tick", key, tick.label1
                yield pid, prefix + "tick", key, tick.label2


def _measure(fig, renderer, minimum):
    pt = renderer.points_to_pixels(1)
    width, height = int(renderer.width), int(renderer.height)
    issues, boxes = {}, []
    for pid, role, key, text in _labels(fig):
        if not text.get_visible() or not text.get_text().strip() or text.get_alpha() == 0:
            continue
        box = text.get_window_extent(renderer)
        size = text.get_fontsize()
        if size < minimum:
            issues[pid, role, "size"] = Finding(
                pid, f"{role} is {size:g} pt (below {minimum:g} pt)", key)
        outside = max(-box.x0, -box.y0, box.x1 - width, box.y1 - height)
        if outside > 1:  # tolerate rounding to whole output pixels
            issues[pid, role, "crop"] = Finding(
                pid, f"{role} extends {outside / pt:.1f} pt beyond the image", "size")
        if role in ("title", "tick"):
            boxes.append((box, pid, role))
    # Sweep left to right, comparing only labels with overlapping horizontal spans.
    active = []
    for box, pid, role in sorted(boxes, key=lambda item: item[0].x0):
        active = [item for item in active if item[0].x1 > box.x0]
        for prev, other, kind in active:
            if other == pid:
                continue
            dx = min(prev.x1, box.x1) - box.x0
            dy = min(prev.y1, box.y1) - max(prev.y0, box.y0)
            if min(dx, dy) > 1:
                a, b = fig._cv_axes[pid].bbox, fig._cv_axes[other].bbox
                gap = "wspace" if min(a.y1, b.y1) > max(a.y0, b.y0) else "hspace"
                issues[tuple(sorted((pid, other))), "collision"] = Finding(
                    pid, f"{role} and {kind} overlap by {min(dx, dy) / pt:.1f} pt",
                    "look.spacing." + gap, other)
        active.append((box, pid, role))
    return list(issues.values())


def linked_scales(doc):
    """Compare only panels referencing the same original fill across different runs.
    Independent layers and the difference row can legitimately have different scales.
    """
    keys = ("vmin", "vmax", "scale", "levels", "nlevels", "cmap", "reverse", "white_first")
    first = {}
    for p in doc["panels"]:
        for j, (lid, layer) in enumerate(figdraw.panel_layers(doc, p)):
            if (lid is None or layer.get("type") != "fill" or not layer.get("on", True)
                    or layer.get("minus") or layer.get("ens")):
                continue
            group = (lid, layer.get("field"), layer.get("units"))
            run = layer.get("run") or p.get("run")
            before, pid, reference = first.setdefault(group, (run, p["id"], layer))
            if run == before:
                continue
            changed = [k for k in keys if reference.get(k) != layer.get(k)]
            if changed:
                yield Finding(p["id"], f"linked {layer['field']} scales differ ({', '.join(changed)})",
                              "layer.cmap", pid, j)


def check(doc, data, minimum=7):
    """Use the final PNG draw event, after savefig has applied crop, pad and exact width.
    Earlier events measure the layout before trimming and must not contribute findings.
    """
    if not doc.get("panels"):
        raise ValueError("Add a panel before checking the figure.")
    fig = figdraw.draw(doc, data)
    findings = None

    def measure(event):
        nonlocal findings
        findings = _measure(fig, event.renderer, minimum)

    cid = fig.canvas.mpl_connect("draw_event", measure)
    try:
        figdraw.save(doc, fig, io.BytesIO(), format="png", **fg.save_kw(doc))
    finally:
        fig.canvas.mpl_disconnect(cid)
    if findings is None:
        raise RuntimeError("The renderer did not report the final layout.")
    findings.extend(linked_scales(doc))
    for p in doc["panels"]:
        pid = p["id"]
        reason = data.get(pid, {}).get("missing") if pid in data else "no panel arrays"
        if reason:
            target = "panels[].time_s" if p["kind"] in ("plan", "xsec", "scene") else None
            findings.append(Finding(pid, f"missing data ({reason})", target))
    for ax, ids, _ in getattr(fig, "_cv_bars", []):
        if not ax.get_visible():
            continue
        label = ax.get_xlabel() or ax.get_ylabel()
        p = next(p for p in doc["panels"] if p["id"] == ids[0])
        fill = next((l for _, l in figdraw.panel_layers(doc, p)
                     if bar_fill(l)), {})
        unit = (fill.get("units") or "").strip()
        if unit and unit != "1" and unit not in label:
            findings.append(Finding(ids[0], f"check colorbar units (expected {unit})",
                                    "look.colorbar.label"))
    return findings
