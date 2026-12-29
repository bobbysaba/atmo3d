"""What a radar run's panels say of a time and a map point: its sweeps, the gate under the
point and the column above it (atmo3d_radar.tool)."""
import numpy as np

from . import beam, ppi

COLUMNS = ("Sweep", "Elevation (°)", "Fixed angle (°)", "Nyquist (m/s)", "Rays",
           "Top at last gate (km)")
COLUMN_DZ = 0.05  # km between the column's sampled heights


def sweep_rows(run, t):
    """The sweeps of time t, a row of COLUMNS each."""
    sw = run.sweeps(t)
    top = beam.gate_position(run.ranges[-1], sw.elev)[0] if len(run.ranges) else \
        np.full(len(sw), np.nan)
    return list(zip(range(len(sw)), np.round(sw.elev, 2), np.round(sw.fixed, 2),
                    np.round(sw.nyquist, 1),
                    [int(np.isfinite(sw.az[k]).sum()) for k in range(len(sw))],
                    np.round(np.atleast_1d(top), 1)))


def gate_names(run, F, shown):
    """The fields a gate's values are given for: the one shown, then the usual ones."""
    names = (shown, F.role("refl"), F.role("u"), F.role("v"), F.role("w"),
             getattr(run, "velocity", None), "velocity_dealiased", "azimuthal_shear",
             "specific_differential_phase",
             "echo_top", "vil", "vil_density")
    return list(dict.fromkeys(n for n in names if n and n in F))


def gate(run, F, t, k, x, y, names):
    """What is at the gate of sweep k under map point x, y: (title, [(name, value)]), where
    it is and fields `names`' values there (F.plane's sweeps, cached as the map's are).
    No rows: the title says why."""
    sw = run.sweeps(t)
    if not 0 <= k < len(sw):
        return f"The volume at {run.time_label(t)} has {len(sw)} sweeps: no sweep {k}.", []
    g = ppi.gate_at(run, t, k, x, y)
    if g is None:
        return f"No gate there in the {sw.label(k)} sweep.", []
    rows = [("Azimuth", f'{g["az"]:.1f}°'), ("Slant range", f'{g["range"]:.2f} km'),
            ("Ground distance", f'{g["ground"]:.2f} km'),
            ("Beam height", f'{g["height"]:.2f} km above the radar')]
    if run.geo is not None:
        lon, lat = run.geo.lonlat(x, y)
        rows.append(("Lat, lon", f"{float(lat):.4f}, {float(lon):.4f}"))
    for n in names:
        if n not in F:
            continue
        d = F[n]
        try:
            at = g if d.ndim == 3 else ppi.gate_at(run, t, 0, x, y)  # (a column: sweep 0's gates)
            v = float(F.plane(n, t, "sweep", k)[at["ray"], at["gate"]]) if at else np.nan
            val = "missing" if not np.isfinite(v) else f"{v:.4g} {d.units}".strip()
        except LookupError as e:  # (not at this time)
            val = str(e)
        rows.append((d.label, val))
    return f'Gate {g["gate"]} of ray {g["ray"]} · {sw.label(k)} sweep', rows


def column(run, F, t, x, y, name, storm=None):
    """Field `name`'s column at map point x, y at time t: dict(z, v) sampled every
    COLUMN_DZ km up to run.ztop (atmo3d_radar.sampler), and dict(z, v, sweep) of each
    sweep's own gate there (its beam's height; sweeps with no gate there left out)."""
    zq = np.arange(0.0, run.ztop + COLUMN_DZ / 2, COLUMN_DZ)
    sw = run.sweeps(t)
    gates = [(k, ppi.gate_at(run, t, k, x, y)) for k in range(len(sw))]
    gates = [(k, g) for k, g in gates if g is not None]

    def both(vol):
        col = run.sample(vol, t, np.full(zq.shape, float(x)), np.full(zq.shape, float(y)),
                         zq)
        pts = np.array([vol[k, g["ray"], g["gate"]] for k, g in gates], np.float32)
        return np.concatenate([col, pts])

    a = np.asarray(F.take(name, t, both, storm), np.float64)
    col, pts = a[:zq.size], a[zq.size:]
    return (dict(z=zq, v=col),
            dict(z=np.array([g["height"] for _, g in gates]), v=pts,
                 sweep=[sw.label(k) for k, _ in gates]))
