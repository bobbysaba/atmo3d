"""A parcel set's trajectories written to netCDF or CSV (parcels.py reads them)."""

import json
import os

import netCDF4
import numpy as np

from .parcel_frames import period
from .parcel_sets import set_path
from .parcel_vars import BLOCK, grid_field, POS, VORTICITY

EXPORT_SKIP = ("mtime",)  # (not written unless asked for)
EXPORT_FORMATS = {".nc": "netCDF", ".csv": "CSV"}
SR = ("x_sr", "y_sr")  # (x, y in a moving frame, when an export is given one)


def export_names(pf, names=None):
    """The variables an export writes: x, y, z, then `names` (None: every variable of
    the output but mtime; "@<field>": a 3D field sampled at the parcels)."""
    names = [n for n in pf.vars if n not in EXPORT_SKIP] if names is None else list(names)
    bad = [n for n in names if not pf.has(n)]
    if bad:
        raise ValueError(f"not parcel variables: {', '.join(bad)}")
    return list(POS) + [n for n in dict.fromkeys(names) if n not in POS]


def export_column(name):
    """The netCDF variable / CSV column of a parcel variable ('@thpert' ->
    'thpert_at_parcels')."""
    from atmo3d.core.export import var_name
    f = grid_field(name)
    return var_name(f) + "_at_parcels" if f else var_name(name)


def export_times(pf, t0=None, t1=None, every=1):
    """Parcel time indices from model time t0 to t1 (s; None: the first / last parcel
    time), each end snapped to the nearest parcel time, every `every`-th."""
    a = 0 if t0 is None else pf.nearest(t0)
    b = pf.nt - 1 if t1 is None else pf.nearest(t1)
    return np.arange(min(a, b), max(a, b) + 1, max(1, int(every)), dtype=np.int64)


def export_format(path):
    """'netCDF' or 'CSV', from the file's extension."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXPORT_FORMATS:
        raise ValueError(f"{path}: a parcel export is .nc (netCDF) or .csv")
    return EXPORT_FORMATS[ext]


def export_bytes(pset, names, nt, fmt="netCDF"):
    """About how large an export is (before compression)."""
    vals = len(pset) * int(nt) * len(names)
    return 4 * vals if fmt == "netCDF" else 11 * (vals + 2 * len(pset) * int(nt))


def export_path(run_path, pset, ext=".nc"):
    """<exports folder>/<run>/parcels/<set name>.nc (next to the saved sets)."""
    return set_path(run_path, pset.name)[:-4] + ext


def export_set(pf, pset, path, names=None, times=None, compress=True, progress=None,
               cancelled=None, shift=None, frame=""):
    """Write the set's trajectories to `path`: netCDF (.nc) with dimensions time and
    parcel, every variable (time, parcel) as CM1 writes them, or CSV (.csv) with one
    row per parcel and time it has a position at (# lines first: the set, units).
    names: see export_names; times: parcel time indices (None: all; export_times).
    Positions in km (x, y grid-relative, z above sea level); "parcel" is CM1's parcel
    number (1..n, the parcel output's own), the set's index + 1.  progress(done,
    total, text) after each variable of each block of parcels; cancelled() is asked
    between them, and a stopped export leaves no file.  shift: frame_shift's (dx, dy)
    over all parcel times, to write x_sr, y_sr too (x, y in that moving frame; frame:
    what it is, frame_label's, and its reference time).  Returns dict(path, format,
    parcels, times, cancelled)."""
    from atmo3d import config
    fmt = export_format(path)
    names = export_names(pf, names)
    cols_out = names + (list(SR) if shift is not None else [])
    ti = np.arange(pf.nt, dtype=np.int64) if times is None else \
        np.asarray(times, dtype=np.int64).ravel()
    if not len(pset) or not len(ti):
        raise ValueError("nothing to export: no parcels" if not len(pset) else
                         "nothing to export: no times")
    path = config.expand(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    span = slice(int(ti.min()), int(ti.max()) + 1)
    sub = ti - span.start
    # the parcels in blocks of at most BLOCK bytes of all variables (whole trajectories
    # of the set, when they are cached or small, or for fields sampled from the 3D output
    # and the w budget's)
    grid = [n for n in names if grid_field(n) or pf.computed(n)]
    whole = {n: None for n in names}
    if grid or len(pset) * (span.stop - span.start) * len(cols_out) * 4 <= BLOCK:
        per = len(pset)
    else:
        per = max(1, BLOCK // (4 * (span.stop - span.start) * len(cols_out)))
    blocks = [(a, min(a + per, len(pset))) for a in range(0, len(pset), per)]
    total, done = len(blocks) * len(cols_out), [0]
    got = {}  # (x, y of the block, for x_sr, y_sr)

    def values(name, a, b):
        if name in SR:
            k = SR.index(name)
            return got.pop(POS[k]) - shift[k][ti][:, None]
        out = _values(name, a, b)
        if shift is not None and name in POS[:2]:
            got[name] = out
        return out

    def _values(name, a, b):
        if per == len(pset) or pf.ready(pset, [name]):
            if whole[name] is None:
                whole[name] = pf.trajectories(pset, [name])[name]
            return whole[name][span][sub, a:b]
        return pf.read(name, pset.ids[a:b], span)[sub]

    def stop():
        return cancelled is not None and cancelled()

    part = path + ".part"
    stopped = False
    try:
        if fmt == "netCDF":
            ds = netCDF4.Dataset(part, "w", format="NETCDF4")
            try:
                _export_header(ds, pf, pset, names, ti, compress, shift, frame)
                for a, b in blocks:
                    for n in cols_out:
                        if stop():
                            stopped = True
                            break
                        ds[export_column(n)][:, a:b] = values(n, a, b)
                        done[0] += 1
                        if progress is not None:
                            progress(done[0], total, f"{n}, parcels {a + 1}–{b}")
                    if stopped:
                        break
            finally:
                ds.close()
        else:
            with open(part, "w", encoding="utf-8") as f:
                for line in _export_notes(pf, pset, names, ti, frame if shift else ""):
                    f.write(f"# {line}\n")
                f.write(",".join(["parcel", "time_s"] + [
                    export_column(n) + ("_km" if n in POS + SR else "")
                    for n in cols_out]) + "\n")
                fmt_row = ["%d", "%.10g"] + ["%.7g"] * len(cols_out)
                for a, b in blocks:
                    cols = []
                    for n in cols_out:
                        if stop():
                            stopped = True
                            break
                        cols.append(values(n, a, b).T.ravel())  # (parcel-major)
                        done[0] += 1
                        if progress is not None:
                            progress(done[0], total, f"{n}, parcels {a + 1}–{b}")
                    if stopped:
                        break
                    pid = np.repeat(pset.ids[a:b] + 1, len(ti))
                    t = np.tile(pf.times[ti], b - a)
                    keep = np.isfinite(cols[0]) & np.isfinite(cols[1])
                    rows = np.column_stack([pid, t] + cols)[keep]
                    np.savetxt(f, rows, fmt=fmt_row, delimiter=",")
    except BaseException:
        _remove(part)
        raise
    if stopped:
        _remove(part)
    else:
        os.replace(part, path)
    return dict(path=path, format=fmt, parcels=len(pset), times=len(ti), cancelled=stopped)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _export_notes(pf, pset, names, ti, frame=""):
    """What an export holds, one line each (CSV # lines; netCDF attributes say it too)."""
    run = pf._run
    per = period(run) if run is not None else None
    lines = [
        f"atmo3d parcel set {pset.name!r}: {len(pset)} parcels"
        + (f" (of {pset.matched} chosen by the rule)" if pset.matched > len(pset) else ""),
        f"rule: {json.dumps(pset.rule, sort_keys=True)}" if pset.rule else
        "rule: none (parcels given by number)",
        f"parcel output: {', '.join(pf.paths)}",
        f"times: {len(ti)} parcel times, {pf.times[ti[0]]:g} to {pf.times[ti[-1]]:g} s",
        "parcel: CM1's parcel number (1..n); x, y km grid-relative, z km above sea level; "
        "nan: no value (the parcel left the domain, or missing)",
        "units: " + ", ".join(f"{export_column(n)} {pf.units(n) or '1'}" for n in names),
    ]
    if pset.provenance:
        lines.append(f"provenance: {json.dumps(pset.provenance, sort_keys=True)}")
    if frame:
        lines.append(f"x_sr, y_sr: x, y km in a frame {frame}")
    if any(grid_field(n) for n in names):
        lines.append("<field>_at_parcels: the run's 3D field at the parcels, trilinear in "
                     "space, linear in time between 3D outputs (nan outside them)")
    if any(n in VORTICITY and pf.computed(n) for n in names):
        lines.append("Relative vorticity tilting and stretching from parcel gradients "
                     "at parcel output times, excluding Coriolis")
    if any(n in ("dwdt", "wres") and pf.computed(n) for n in names):
        lines.append("dwdt, wres: Dw/Dt along the parcel (centred differences of its w over "
                     "the parcel times) and Dw/Dt - b - vpg")
    if per:
        lines.append("periodic: x, y jump by the domain length where a parcel wraps "
                     f"(period {', '.join('-' if p is None else f'{p:g} km' for p in per)})")
    return lines


def _export_header(ds, pf, pset, names, ti, compress, shift=None, frame=""):
    """Dimensions, coordinates, global attributes and the (empty) variables."""
    import datetime
    from atmo3d import __version__
    from atmo3d.core.export import cf_units
    run = pf._run
    nt, n = len(ti), len(pset)
    ds.createDimension("time", nt)
    ds.createDimension("parcel", n)
    v = ds.createVariable("time", "f8", ("time",))
    v.setncatts(dict(long_name="model time", units="s", axis="T"))
    v[:] = pf.times[ti]
    v = ds.createVariable("parcel", "i4", ("parcel",))
    v.setncatts(dict(long_name="parcel number in the parcel output (CM1's, 1..n)"))
    v[:] = pset.ids + 1
    chunks = (nt, max(1, min(n, (1 << 20) // nt)))
    for name in names:
        u = pf.units(name)
        v = ds.createVariable(export_column(name), "f4", ("time", "parcel"),
                              fill_value=np.float32(np.nan), zlib=compress, complevel=1,
                              shuffle=compress, chunksizes=chunks)
        a = dict(long_name=pf.long_name(name) + (" at the parcels" if grid_field(name)
                                                 else ""),
                 units=cf_units(u), atmo3d_name=name)
        if cf_units(u) != (u or "1"):
            a["units_shown"] = u
        if grid_field(name):
            a["comment"] = ("the run's 3D field at the parcels: trilinear in space, "
                            "linear in time between 3D outputs (NaN outside them)")
        v.setncatts(a)
    for c, ax in (("x", "X"), ("y", "Y")):
        ds[c].setncatts(dict(axis=ax, comment="grid-relative"))
    ds["z"].setncatts(dict(positive="up", comment="above sea level"))
    for c in SR if shift is not None else ():
        v = ds.createVariable(c, "f4", ("time", "parcel"), fill_value=np.float32(np.nan),
                              zlib=compress, complevel=1, shuffle=compress, chunksizes=chunks)
        v.setncatts(dict(long_name=f"{c[0]} in a frame {frame}", units="km",
                         comment=f"{c[0]} minus how far the frame moved across the grid "
                                 "since its reference time"))
    notes = _export_notes(pf, pset, names, ti, frame if shift is not None else "")
    atts = {
        "Conventions": "CF-1.8",
        "title": f"atmo3d parcel set {pset.name}",
        "source": f"CM1 parcel output {', '.join(pf.paths)}",
        "history": f"{datetime.datetime.now().isoformat(timespec='seconds')} "
                   f"atmo3d {__version__} parcel export",
        "atmo3d_version": __version__,
        "atmo3d_set": pset.name,
        "atmo3d_rule": json.dumps(pset.rule, sort_keys=True),
        "atmo3d_matched": np.int64(pset.matched),
        "comment": "; ".join(notes[4:]),
    }
    if pset.provenance:
        atts["atmo3d_provenance"] = json.dumps(pset.provenance, sort_keys=True)
    if run is not None:
        atts.update(atmo3d_run=run.path, umove=run.umove, vmove=run.vmove)
        per = period(run)
        if per:
            atts["atmo3d_period_km"] = np.array([np.nan if p is None else p for p in per])
    ds.setncatts(atts)
