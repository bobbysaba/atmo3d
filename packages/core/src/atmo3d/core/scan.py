"""A run's output files: their times and fields, and whether a running model still writes them."""

import os
import time

import netCDF4

from . import pool
from .jobs import IO_LOCK

SCAN_POOL = 24  # files from which the first scan of a run goes to the reader processes


def _scan_worker(files):
    """[(time s, names of the (time, ...) 2D/3D fields)] of CM1 output files."""
    out = []
    for f in files:
        with netCDF4.Dataset(f) as d:
            out.append((float(d["time"][0]),
                        sorted(n for n, v in d.variables.items()
                               if v.dimensions[:1] == ("time",) and v.ndim in (3, 4))))
    return out


def scan_files(files, workers=1):
    """(times, field names) of CM1 output files, one entry a file: each is opened once,
    shared out over the reader processes when there are many (a run of hundreds of
    files opens in a fraction of the time)."""
    files = list(files)
    if workers > 1 and len(files) >= SCAN_POOL:
        step = max(4, -(-len(files) // (4 * workers)))
        parts = [files[i:i + step] for i in range(0, len(files), step)]
        got = [r for part in pool.get(workers).map(_scan_worker, parts) for r in part]
    else:
        with IO_LOCK:  # (netCDF/HDF5 is not thread safe)
            got = _scan_worker(files)
    return [g[0] for g in got], [g[1] for g in got]


def settle_seconds():
    """Seconds an output file must have gone unchanged to count as finished
    (config settle_seconds)."""
    from .. import config
    try:
        return max(0, int(config.get("settle_seconds")))
    except (TypeError, ValueError):
        return 60


def readable(path):
    """Does this netCDF file open, with its time record written?  (A file another
    process is writing may be locked, or not have its header or first record yet.)"""
    try:
        with IO_LOCK, netCDF4.Dataset(path) as d:
            tdim = d.dimensions.get("time") or d.dimensions.get("Time")
            return tdim is None or len(tdim) > 0
    except (OSError, RuntimeError, KeyError, ValueError):
        return False


def in_progress(path, settle=None, now=None):
    """Might this output file still be being written: changed within `settle` seconds
    (default settle_seconds()), or not (yet) readable?"""
    settle = settle_seconds() if settle is None else settle
    try:
        age = (time.time() if now is None else now) - os.path.getmtime(path)
    except OSError:
        return True
    if abs(age) < settle:  # (abs: a clock a little ahead of this one)
        return True
    return not readable(path)


def finished(files, run_path=None):
    """How many of `files` (in output order) are finished: a running model writes only
    its newest output, so files are dropped from the end while in_progress.  A file
    that will not open further back is left for the reader to report.  run_path: the
    run's folder (atmo3d's demo runs are written whole: all finished)."""
    if run_path is not None:
        from .. import demo
        if demo.is_demo(run_path):
            return len(files)
    settle, now = settle_seconds(), time.time()
    n = len(files)
    while n and in_progress(files[n - 1], settle, now):
        n -= 1
    return n


def busy_note(busy):
    """A line about output files left out because they are still being written."""
    if not busy:
        return ""
    names = ", ".join(os.path.basename(f) for f in busy[:3]) + (" ..." if len(busy) > 3
                                                                else "")
    return (f"{len(busy)} file{'s' if len(busy) > 1 else ''} still being written, not "
            f"loaded ({names}): Reload run picks {'them' if len(busy) > 1 else 'it'} up "
            f"once finished")
