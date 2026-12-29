"""Annotations: text, markers, lines, shapes, curves and fronts, and when each shows."""

import numpy as np
import matplotlib
from matplotlib.colors import to_rgba
from matplotlib.patches import Circle, Ellipse, PathPatch, Rectangle
from matplotlib.path import Path
from matplotlib.patheffects import AbstractPathEffect, withStroke
from matplotlib.transforms import IdentityTransform

from .base import ann_on

# A front's own colours (a mark's "color" blank), its symbols in turn along it (a triangle, a half
# circle, an open arc), and whether they take turns on its two sides too.
FRONTS = {"cold": (("#1456af",), ("tri",), False), "warm": (("#cc3239",), ("half",), False),
          "stationary": (("#1456af", "#cc3239"), ("tri", "half"), True),
          "occluded": (("#853c99",), ("tri", "half"), False),
          "outflow": (("#244683",), ("arc",), False)}
HALO = 2.5  # (points a mark's outline adds to its line)


def ann_now(a, i, t, anns):
    """Whether annotation a shows in panel i at time t (model s; None: a panel of every time).
    Its "show": all; hold: from its "time_s" to its "end_s", or to the next time the same mark
    ("of") was drawn there; once: at its time only."""
    at, show = a.get("time_s"), a.get("show") or "all"
    if show == "all" or at is None or t is None:
        return True
    if show == "once":
        return abs(t - at) <= 1.0
    if t < at - 1.0 or a.get("end_s") is not None and t > a["end_s"] + 1.0:
        return False
    return a.get("of") is None or not any(
        b.get("of") == a["of"] and (b.get("show") or "all") != "all" and b.get("time_s") is not None
        and at < b["time_s"] <= t + 1.0 and ann_on(b, i) for b in anns)


def ann_path(pts, smooth=True, closed=False):
    """The path through points pts: a Catmull-Rom curve (the browser draws the same one while it is
    dragged: studio.ts), or straight between them."""
    p = np.asarray(pts, dtype=float)
    if closed:
        return Path(np.vstack([p, p[:1]]), closed=True)
    if not smooth or len(p) < 3:
        return Path(p)
    q = np.vstack([p[:1], p, p[-1:]])
    out = [p[0]]
    for a, b, c, d in zip(q, q[1:], q[2:], q[3:]):
        out += [b + (c - a) / 6.0, c - (d - b) / 6.0, c]
    return Path(out, [Path.MOVETO] + [Path.CURVE4] * (len(out) - 1))


class FrontLine(AbstractPathEffect):
    """A path drawn as a front: its line, with symbols `size` points wide every `gap` points or so,
    on the right of the way it was drawn (flip: the left).  They are placed while drawing, so
    their size and spacing are the same at every scale and in every file format."""

    def __init__(self, front, color, size, gap, flip, halo):
        super().__init__()
        self.colors, self.shapes, self.turns = FRONTS.get(front, FRONTS["cold"])
        self.colors = (color,) if color else self.colors
        self.size = max(size, 1.0)
        self.gap = max(gap, 1.05 * self.size)
        self.flip, self.halo = flip, halo

    def _pieces(self, xy, px):
        """[(path in pixels, its colour's number, filled)] of polyline xy (px: pixels in a point)."""
        xy = xy[np.r_[True, np.hypot(*np.diff(xy, axis=0).T) > 0]]
        if len(xy) < 2:
            return []
        s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]

        def at(d):
            return np.stack([np.interp(d, s, xy[:, 0]), np.interp(d, s, xy[:, 1])], axis=-1)

        n = max(1, int(round(s[-1] / (self.gap * px))))
        step, r = s[-1] / n, 0.5 * min(self.size * px, s[-1])
        if len(self.colors) == 1:
            out = [(Path(xy), 0, False)]
        else:  # (each stretch in its symbol's colour)
            out = [(Path(np.vstack([at(k * step), xy[(s > k * step) & (s < (k + 1) * step)],
                                    at((k + 1) * step)])), k % 2, False) for k in range(n)]
        th = np.linspace(0.0, np.pi, 25)
        for k in range(n):
            mid = (k + 0.5) * step
            a, b = at(max(mid - r, 0.0)), at(min(mid + r, s[-1]))
            along = (b - a) / (np.hypot(*(b - a)) or 1.0)
            left = bool(self.flip) != (self.turns and k % 2 == 1)
            across = np.array([along[1], -along[0]]) * (-1.0 if left else 1.0)
            shape = self.shapes[k % len(self.shapes)]
            u, v = ([-1.0, 0.0, 1.0], [0.0, 1.5, 0.0]) if shape == "tri" else (-np.cos(th), np.sin(th))
            edge = at(mid) + r * (np.outer(u, along) + np.outer(v, across))
            out.append((ann_path(edge, False, closed=shape != "arc"), k % len(self.colors), shape != "arc"))
        return out

    def draw_path(self, renderer, gc, tpath, affine, rgbFace):
        px = renderer.points_to_pixels(1.0)
        pieces = [q for xy in tpath.to_polygons(affine, closed_only=False) for q in self._pieces(xy, px)]
        width, dashes = gc.get_linewidth(), gc.get_dashes()
        for under in (True, False) if self.halo else (False,):
            for path, k, filled in pieces:
                color = to_rgba(self.halo if under else self.colors[k])
                own = renderer.new_gc()
                own.copy_properties(gc)
                own.set_foreground(color, isRGBA=True)
                own.set_linewidth((0.5 * width if filled else width) + (HALO * px if under else 0.0))
                if filled or under:
                    own.set_dashes(0, None)
                else:
                    own.set_dashes(*dashes)
                renderer.draw_path(own, path, IdentityTransform(), color if filled else None)
                own.restore()


def _annotate(ax, i, anns, fs, t=None):
    """The annotations of panel i that show at its time t (ann_now), in data coordinates or as
    fractions of the panel (coords 'axes').  In a skew-T, data coordinates are temperature (deg C)
    and pressure (hPa)."""
    skew = getattr(ax, "_cv_skew", None)
    for a in anns:
        if not ann_on(a, i) or a.get("kind") == "legend" or not ann_now(a, i, t, anns):
            continue  # (legend: legend_handles)
        data = a.get("coords") != "axes"
        tr = ax.transData if data else ax.transAxes
        kind = a.get("kind", "text")
        col, lw = a.get("color") or "k", float(a.get("lw", 1.5))
        size = float(a.get("size") or fs)
        x, y = float(a.get("x", 0.0)), float(a.get("y", 0.0))
        x2, y2 = float(a.get("x2", x)), float(a.get("y2", y))
        txt = str(a.get("text", ""))
        wt = "bold" if a.get("bold") else "normal"
        halo = ("k" if matplotlib.rcParams["text.color"] == "white" else "w") if a.get("outline") else None

        def drawn(art, width=lw):
            if halo:
                art.set_path_effects([withStroke(linewidth=width + HALO, foreground=halo)])
            return art

        if skew and data and kind in ("vline", "box"):  # isotherms are skewed lines
            T = [x, x] if kind == "vline" else [x, x2, x2, x, x]
            p = list(ax.get_ylim()) if kind == "vline" else [y, y, y2, y2, y]
            drawn(ax.plot(*_skewed(skew, T, p), color=col, lw=lw,
                          ls=a.get("ls", "--" if kind == "vline" else "-"))[0])
            if kind == "vline" and txt:  # (at the bottom: its top is often off the panel)
                drawn(ax.text(*_skewed(skew, x, max(p)), f" {txt}", color=col, fontsize=fs * 0.85,
                              weight=wt, ha="left", va="bottom", clip_on=True), 0.0)
            continue
        if skew and data:
            (x, x2), (y, y2) = _skewed(skew, [x, x2], [y, y2])
        if kind == "text":
            drawn(ax.text(x, y, txt, transform=tr, color=col, fontsize=size, weight=wt,
                          ha="center", va="center", clip_on=True), 0.0)
        elif kind == "marker":
            drawn(ax.plot([x], [y], transform=tr, ls="none", marker=a.get("marker", "x"), ms=size,
                          mew=lw, color=col, mfc="none" if a.get("marker") in ("o", "s") else col)[0])
            if txt:
                drawn(ax.annotate(txt, (x, y), xycoords=tr, xytext=(0.6 * size, 0.6 * size),
                                  textcoords="offset points", color=col, fontsize=fs, weight=wt), 0.0)
        elif kind == "arrow":  # from (x, y) (the text) to (x2, y2)
            t_ = drawn(ax.annotate(txt, xy=(x2, y2), xycoords=tr, xytext=(x, y), textcoords=tr,
                                   color=col, fontsize=size, weight=wt, ha="center", va="center",
                                   arrowprops=dict(arrowstyle="-|>", color=col, lw=lw,
                                                   shrinkA=2, shrinkB=0)), 0.0)
            drawn(t_.arrow_patch)
        elif kind == "line":
            drawn(ax.plot([x, x2], [y, y2], transform=tr, color=col, lw=lw,
                          ls=a.get("ls", "-"))[0])
        elif kind in ("vline", "hline"):
            drawn((ax.axvline if kind == "vline" else ax.axhline)(
                x if kind == "vline" else y, color=col, lw=lw, ls=a.get("ls", "--")))
            if txt:
                drawn(ax.text(x if kind == "vline" else 0.01, 0.98 if kind == "vline" else y,
                              txt, transform=(ax.get_xaxis_transform() if kind == "vline"
                                              else ax.get_yaxis_transform()),
                              color=col, fontsize=fs * 0.85, weight=wt,
                              ha="left", va="top" if kind == "vline" else "bottom"), 0.0)
        elif kind == "box":
            drawn(ax.add_patch(Rectangle((min(x, x2), min(y, y2)), abs(x2 - x), abs(y2 - y),
                                         transform=tr, fill=False, ec=col, lw=lw,
                                         ls=a.get("ls", "-"))))
        elif kind == "circle":  # centre (x, y), radius r
            drawn(ax.add_patch(Circle((x, y), float(a.get("r", 1.0)), transform=tr, fill=False,
                                      ec=col, lw=lw, ls=a.get("ls", "-"))))
        elif kind == "ellipse":  # (as large as fits between the corners)
            drawn(ax.add_patch(Ellipse((0.5 * (x + x2), 0.5 * (y + y2)), abs(x2 - x), abs(y2 - y),
                                       transform=tr, fill=False, ec=col, lw=lw,
                                       ls=a.get("ls", "-"))))
        elif kind in ("curve", "front", "polygon") and len(a.get("pts") or []) > 1:
            pts = np.asarray(a["pts"], dtype=float)
            if skew and data:
                pts = np.stack(_skewed(skew, pts[:, 0], pts[:, 1]), axis=-1)
            line = ax.add_patch(PathPatch(
                ann_path(pts, a.get("smooth", True), kind == "polygon"), transform=tr, fill=False,
                ec=col, lw=lw, ls=a.get("ls", "-"), capstyle="round", joinstyle="round"))
            if kind == "front":
                line.set_path_effects([FrontLine(a.get("front"), a.get("color"), size,
                                                 float(a.get("gap") or 24.0), a.get("flip"), halo)])
            else:
                drawn(line)


def _skewed(skew, T, p):
    """Skew-T axes coordinates of temperatures T (deg C) at pressures p (hPa)."""
    k, pb = skew
    T, p = np.asarray(T, dtype=float), np.asarray(p, dtype=float)
    return T + k * np.log(pb / np.maximum(p, 1e-6)), p
