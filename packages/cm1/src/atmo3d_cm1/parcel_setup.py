"""How a run's parcels were set up: where they were seeded (the lattice found at the
first parcel time, else the box they fill), when they were written, which variables,
and the CM1 settings, from the run's log (cm1.print.out) when there is one, else its
namelist.  CM1 does not print the seeding itself (init3d.F sets it)."""
import glob
import os
import re
from html import escape

import numpy as np

LOG_GLOBS = ("*print.out*", "*.out", "*.log")
HEAD = 64 * 1024  # bytes of a candidate read to tell a CM1 log
MAX_LINES = 50_000  # lines of the log read at most (its settings are at the top)
SETTINGS = ("iprcl", "prclfrq", "nparcels", "ptype", "irst", "rstnum")
_ASSIGN = re.compile(r"^\s*(\w+)\s*=\s*(\S+)\s*$")
_WRITE = re.compile(r"Writing parcels at time:\s*(\S+)")


def find_log(run_path):
    """The run folder's newest CM1 log that has parcel settings, or None."""
    seen, found = set(), []
    for pat in LOG_GLOBS:
        for p in glob.glob(os.path.join(run_path, pat)):
            if p in seen or not os.path.isfile(p):
                continue
            seen.add(p)
            try:
                with open(p, "rb") as f:
                    head = f.read(HEAD)
            except OSError:
                continue
            if b"iprcl" in head and b"nparcels" in head:
                found.append(p)
    return max(found, key=os.path.getmtime) if found else None


def read_log(path):
    """{settings: {name: value} (the first of each, prcl_* switches and SETTINGS),
    restart: bool, restart_parcels: False when the restart file had none, first_write:
    model time (s) of the first parcel write, or None}."""
    out = dict(path=path, settings={}, restart=False, restart_parcels=None,
               first_write=None)
    s = out["settings"]
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if i >= MAX_LINES:
                break
            m = _ASSIGN.match(line)
            if m:
                k = m.group(1).lower()
                if (k in SETTINGS or k.startswith("prcl_")) and k not in s:
                    s[k] = _number(m.group(2))
                continue
            if "This is a restart" in line:
                out["restart"] = True
            elif "no parcel data in the restart file" in line:
                out["restart_parcels"] = False
            elif (m := _WRITE.search(line)) is not None:
                out["first_write"] = _number(m.group(1))
                break  # (past the setup)
    return out


def _number(v):
    try:
        f = float(v.lower().replace("d", "e"))
    except ValueError:
        return v
    return int(f) if f.is_integer() else f


def summary(pf, run):
    """What the Setup tab shows (read from the files: run it in a pool)."""
    lat = pf.lattice() if pf.nt else None
    box = None
    if lat is None and pf.nt:
        xyz = pf.positions(0)
        box = [(float(np.nanmin(a)), float(np.nanmax(a))) if np.isfinite(a).any()
               else None for a in xyz]
    log = None
    path = find_log(run.path)
    if path:
        try:
            log = read_log(path)
        except OSError:
            log = None
    nml = getattr(run, "nml", None) or {}
    return dict(lattice=lat, box=box, log=log,
                nml={k: _number(str(v)) for k, v in nml.items()
                     if k in SETTINGS or k.startswith("prcl_")})


def _hms(s):
    s = int(round(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _axis(c, v0, d, n):
    if n == 1:
        return f"{c} = {v0:g} km (1)"
    return f"{c} {v0:g} to {v0 + d * (n - 1):g} km every {d * 1000:.4g} m ({n})"


def html(pf, info):
    """The Setup tab's text for summary()'s info."""
    rows = []
    if hasattr(pf, "describe"):  # (traced by atmo3d)
        rows.append(f"<b>Traced by atmo3d</b>: {escape(pf.describe())}")
    lat, box = info["lattice"], info["box"]
    seed = f"<b>Seeding</b> · {pf.n:,} parcels"
    if lat:
        seed += (f" on a {lat['nx']} × {lat['ny']} × {lat['nz']} grid<br>"
                 + "<br>".join(_axis(c, lat[c + "0"], lat["d" + c], lat["n" + c])
                               for c in "xyz"))
    elif box:
        seed += ", not on a regular grid; at the first parcel time they fill<br>" + \
            "<br>".join(f"{c} {lo:g} to {hi:g} km" for c, b in zip("xyz", box) if b
                        for lo, hi in [b])
    rows.append(seed)
    t = pf.times
    dt = float(np.median(np.diff(t))) if pf.nt > 1 else 0.0
    log, nml = info["log"], info["nml"]
    timing = (f"<b>Timing</b> · {pf.nt} times, {_hms(t[0])} to {_hms(t[-1])}"
              + (f", every {dt:g} s" if dt else ""))
    if log["restart"] if log else nml.get("irst") == 1:
        rst = (log["settings"] if log else nml).get("rstnum")
        timing += "<br>The run is a restart" + (f" (rstnum {rst})" if rst else "")
        if log and log["restart_parcels"] is False:
            timing += ("; its restart file had no parcels, so they were seeded at the "
                       "restart" + (f", {_hms(log['first_write'])}"
                                    if log["first_write"] is not None else ""))
    rows.append(timing)
    names = [n for n in pf.vars if n != "mtime"]
    rows.append("<b>Variables</b> · " + ", ".join(
        escape(n) + (f" ({escape(pf.units(n))})" if pf.units(n) else "") for n in names))
    s = log["settings"] if log else nml
    if s:
        src = os.path.basename(log["path"]) if log else "namelist.input"
        main = [f"{k} = {s[k]}" for k in ("iprcl", "prclfrq", "ptype") if k in s]
        on = sorted(k[5:] for k, v in s.items() if k.startswith("prcl_") and v == 1)
        off = sorted(k[5:] for k, v in s.items() if k.startswith("prcl_") and v == 0)
        lines = [" · ".join(main)] if main else []
        if on:
            lines.append("prcl_ on: " + ", ".join(on))
        if off:
            lines.append("prcl_ off: " + ", ".join(off))
        rows.append(f"<b>CM1 settings</b> (from {escape(src)})<br>" + "<br>".join(lines))
    else:
        rows.append("<b>CM1 settings</b> · no log (cm1.print.out) or namelist.input "
                    "in the run folder")
    return '<div class="cv-hint" style="line-height:1.45">' + \
        "<br><br>".join(rows) + "</div>"
