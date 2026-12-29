"""Timing log for Explore's maps:  atmo3d RUN --timing FILE

Every map update is timed and written as one JSON line, split into where the time goes:

    queue    the longest a map request of the update waited in the browser for one of
             its six connections to the service
    read     reading model output in the job (about 0 when the fields were cached;
             disk_reads counts the whole fields and single levels read from disk)
    compute  the rest of the job (derived fields, contours)
    echo     the rest of the round trip: network both ways, unpacking and drawing
    browser  the drawing alone (part of echo)
    bytes    sent to the browser for it
    total    request -> drawn in the browser: about click to picture

plus a ping (an empty round trip) when the page loads and every minute, and the page
load itself.  Keep the tab in front while timing: a hidden tab does not draw.  Summary of a
log:  atmo3d bench --report FILE"""

import json
import os
import platform
import socket
import threading
import time
from functools import wraps

_write_lock = threading.Lock()


# ------------------------------------------------------------------ reads
class Reads:
    """Read seconds and fields read from disk by one job, on its own thread and on the
    helper threads it hands its count to (core.run.carry: ahead() of a loop over
    times, a section's layers).  secs is wall time while at least one of them reads,
    so reads side by side count once."""

    def __init__(self):
        self.secs, self.fields = 0.0, 0
        self._busy, self._t0 = 0, 0.0
        self._lock = threading.Lock()

    def add(self, n):
        with self._lock:
            self.fields += n

    def start(self):
        with self._lock:
            if self._busy == 0:
                self._t0 = time.perf_counter()
            self._busy += 1

    def stop(self):
        with self._lock:
            self._busy -= 1
            if self._busy == 0:
                self.secs += time.perf_counter() - self._t0


_reads = threading.local()  # .count: the Reads of the job on this thread; .depth


def _count():
    c = getattr(_reads, "count", None)
    if c is None:  # (a thread no job handed its count to: counted, unseen)
        c = _reads.count = Reads()
    return c


def _swap_count(c):
    old, _reads.count = getattr(_reads, "count", None), c
    return old


def _carry_count():
    """Helper threads of a job add to its count (registered once)."""
    from . import run as R
    if not any(pair[0] is _count for pair in R.CARRIED):
        R.CARRIED.append((_count, _swap_count))


def counting():
    """A new read count for the job starting on this thread (returned)."""
    _carry_count()
    _reads.count = Reads()
    return _reads.count


def _timed_read(run, f, kind):
    """f, with its time added to the read time of the calling thread's job (outermost
    call only: read_level can call load_volumes), and the disk reads it makes counted:
    kind "volumes" (load_volumes: the fields not cached), "levels" (read_levels /
    read_heights: the fields not cached), "plane" (read_level / read_box: one, unless
    its field is cached), "boxes" (read_boxes: its fields) or "other" (one)."""
    @wraps(f)
    def g(*a, **k):
        depth = getattr(_reads, "depth", 0)
        count = _count()
        try:
            if kind == "volumes":
                names, t = a[0], a[1] if len(a) > 1 else k.get("t")
                n = sum(run.cached(x, t) is None for x in dict.fromkeys(names))
            elif kind == "levels":
                n = sum(run.cached(x, a[1]) is None for x in dict.fromkeys(a[0])) \
                    if depth == 0 else 0
            elif kind == "plane":
                n = int(depth == 0 and run.cached(a[0], a[1]) is None)
            elif kind == "boxes":
                n = len(dict.fromkeys(a[0])) if depth == 0 else 0
            else:
                n = int(depth == 0)
            count.add(n)
        except Exception:  # noqa: BLE001
            pass
        _reads.depth = depth + 1
        if depth == 0:
            count.start()
        try:
            return f(*a, **k)
        finally:
            _reads.depth = depth
            if depth == 0:
                count.stop()
    return g


def time_reads(run):
    """Time a run's reads (once per run: runs are shared by the browser sessions)."""
    if getattr(run, "_cv_timed", False):
        return
    for name, kind in (("read_level", "plane"), ("read_sweep", "plane"),
                       ("load_volumes", "volumes"),
                       ("read_levels", "levels"), ("read_heights", "levels"),
                       ("reduce_levels", "plane"),
                       ("read_box", "plane"), ("read_boxes", "boxes"),
                       ("mean_profiles", "other"),
                       ("_read_volume_local", "plane")):
        f = getattr(run, name, None)
        if f is not None:
            setattr(run, name, _timed_read(run, f, kind))
    run._cv_timed = True


# ------------------------------------------------------------------ log
def write(path, rec):
    if not path:
        return
    rec = dict(rec, at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    with _write_lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")


def run_info(run):
    """What the log's first line says about the machine and the run."""
    return dict(host=socket.gethostname(), cpus=os.cpu_count(),
                job=os.environ.get("PBS_JOBID") or os.environ.get("SLURM_JOB_ID"),
                python=platform.python_version(), run=run.path,
                model=getattr(run, "model_label", ""),
                grid=[run.ni, run.nj, run.nk] if run.grid else None,
                times=len(run.times), workers=getattr(run, "workers", None))


def start(path, run=None):
    """Start a timing log at `path` with its first line; returns its full path."""
    path = os.path.abspath(os.path.expanduser(path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write(path, dict(kind="start", **(run_info(run) if run is not None else
                                      dict(host=socket.gethostname(), cpus=os.cpu_count()))))
    return path


# ------------------------------------------------------------------ summary
def _med(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


PARTS = ("queue", "read", "compute", "echo", "browser", "total")


def summarize(path, out=print):
    """Median timings of a log, per view and cached / not cached."""
    recs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                recs.append(json.loads(line))
            except ValueError:
                continue
    for r in recs:
        if r.get("kind") == "start":
            out(f"{r.get('host')} ({r.get('cpus')} CPUs, job {r.get('job') or 'none'}), "
                f"run {r.get('run', '?')} {r.get('grid', '')} {r.get('times', '')} times, "
                f"{r.get('workers')} readers")
    pages = [r for r in recs if r.get("kind") == "page"]
    for r in pages:
        out(f"page load: built {r['build']:.2f} s, in the browser after {r['load']:.2f} s, "
            f"{(r['bytes'] or 0) / 1e6:.2f} MB")
    pings = [r["net"] for r in recs if r.get("kind") == "ping"]
    if pings:
        out(f"ping (network round trip): median {_med(pings) * 1000:.0f} ms over "
            f"{len(pings)}")
    views = [r for r in recs if r.get("kind") == "view"]
    if not views:
        out("no view updates in the log")
        return
    out("")
    out("median seconds (bytes in MB)")
    head = f"{'view':<5}{'cached':<8}{'n':>4}" + "".join(f"{p:>9}" for p in PARTS) \
        + f"{'MB':>8}{'missed':>8}"
    out(head)
    out("-" * len(head))
    for view in dict.fromkeys(r["view"] for r in views):
        for cached in (False, True):
            rs = [r for r in views if r["view"] == view and r.get("cached") == cached
                  and not r.get("error")]
            if not rs:
                continue
            row = f"{view:<5}{'yes' if cached else 'no':<8}{len(rs):>4}"
            for p in PARTS:
                m = _med([r.get(p) for r in rs])
                row += f"{'-' if m is None else f'{m:.3f}':>9}"
            mb = _med([r.get("bytes") for r in rs])
            row += f"{'-' if mb is None else f'{mb / 1e6:.2f}':>8}"
            row += f"{sum(r.get('superseded', 0) for r in rs):>8}"
            out(row)
    errs = [r for r in views if r.get("error")]
    if errs:
        out(f"\n{len(errs)} update(s) ended in an error (left out above), e.g. "
            f"{errs[0]['error']}")
    out("\nmissed: requests replaced by a newer one before they were drawn (e.g. while "
        "dragging the time slider)")
