"""The first isosurfaces and vectors a 3D scene's Add gives."""

ISO_MAX = VEC_MAX = PAR_MAX = 6


def next_iso(F, isos):
    """A new isosurface after `isos`: reflectivity 30 dBZ first, then updraft 10 m/s, then the
    last one's field."""
    have = [(e.get("var"), e.get("val")) for e in isos]
    return next((dict(var=v, val=x, color=c, op=o) for v, x, c, o in (
        (F.role(r), x, c, o) for r, x, c, o in (
            ("refl", 30.0, "#7dd3fc", 0.25), ("w", 10.0, "#f97316", 0.85),
            ("w", -5.0, "#3b82f6", 0.7))) if v and (v, x) not in have),
        dict(var=have[-1][0] if have else None, val=0.0, color="#a3a3a3", op=0.5))


def next_vec(run, vecs):
    """A new plane of vectors after `vecs`."""
    lv = [float(e.get("level") or 0.0) for e in vecs]
    return dict(level=max(lv) + 1.0 if lv else 0.0,
                frame="grid" if (run.umove or run.vmove) else "ground",
                color=("#000000", "#b45309", "#0e7490")[len(lv) % 3])
