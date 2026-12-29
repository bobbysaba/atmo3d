"""Offline geographic context for a map (GET /api/geo): what a run can show and why not.

Everything comes from the run (Run.geo, a radar's Run.site) and the boundary lines that
ship with atmo3d (core/geo.py, data/boundaries.npz). Nothing is downloaded. A grid
without a map projection (CM1 and other idealized runs) gets no lines, only the reason.
Lines are projected into the grid's km; the data never move.
"""

import numpy as np

from ..core import geo as G

UNPROJECTED = ("This dataset's grid has no map projection. Coordinates are model km as "
               "written in its files, so boundaries, places and radar sites cannot be placed.")
# layers the plan asks for that have no offline source yet (shown, with the reason)
NO_SOURCE = {"roads": ("Roads", "No offline road source ships with atmo3d."),
             "places": ("Populated places", "No offline place-name source ships with atmo3d.")}
WATER = {"coastlines", "lakes"}
RING_KM = 50.0  # range-ring spacing


def flat(x, y, digits=3):
    """x, y (NaN between lines) as one JSON-safe list per axis, None between lines."""
    def tidy(a):
        a = np.round(np.asarray(a, np.float64), digits)
        return [None if v != v else float(v) for v in a]
    return tidy(x), tidy(y)


def radar_site(run, geo):
    """The radar's position (km) and rings out to its farthest gate, or None."""
    site = getattr(run, "site", None)
    if site is None or not all(np.isfinite(site[:2])):
        return None
    lat, lon = float(site[0]), float(site[1])
    x, y = geo.xy(lon, lat)
    ranges = np.asarray(getattr(run, "ranges", []), np.float64)
    far = float(np.nanmax(ranges)) if ranges.size else 0.0
    rings = [RING_KM * k for k in range(1, int(far // RING_KM) + 1)]
    return dict(name=getattr(run, "instrument", "") or "radar", lat=lat, lon=lon,
                x=float(x), y=float(y), rings=rings)


def describe(run):
    geo = getattr(run, "geo", None)
    rows = []
    if geo is None:
        rows = [dict(kind=k, label=G.KIND_LABELS[k], available=False, reason=UNPROJECTED)
                for k in G.KINDS]
        rows += [dict(kind=k, label=label, available=False, reason=UNPROJECTED)
                 for k, (label, _) in NO_SOURCE.items()]
        rows.append(dict(kind="radar", label="Radar sites and range rings", available=False,
                         reason=UNPROJECTED))
        return dict(supported=False, reason=UNPROJECTED, layers=rows)
    lines = {}
    for kind in G.KINDS:
        x, y = geo.lines(kind)
        if len(x):
            lines[kind] = dict(zip("xy", flat(x, y)))
        rows.append(dict(kind=kind, label=G.KIND_LABELS[kind], available=True,
                         water=kind in WATER, shown=kind in G.SHOWN, empty=not len(x)))
    rows += [dict(kind=k, label=label, available=False, reason=why)
             for k, (label, why) in NO_SOURCE.items()]
    site = radar_site(run, geo)
    rows.append(dict(kind="radar", label="Radar sites and range rings", available=site is not None,
                     shown=site is not None, **({} if site else dict(
                         reason="Only a radar dataset's own site is known: no radar site "
                                "table ships with atmo3d."))))
    gx, gy, labels, step = G.graticule(geo)
    x0, x1, y0, y1 = geo.limits
    return dict(supported=True, layers=rows, lines=lines, radar=site,
                graticule=dict(zip("xy", flat(gx, gy)), step=step,
                               labels=[dict(x=float(a), y=float(b), text=t, edge=e)
                                       for a, b, t, e in labels]),
                lonlat=G.lonlat_table(geo, (x0, x1), (y0, y1)),
                misfit_km=geo.misfit)
