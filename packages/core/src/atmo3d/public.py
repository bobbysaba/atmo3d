"""Public mode: a view-only atmo3d for a demo anyone can open (atmo3d --public RUN ...).

The server shows the runs it was started with, and nothing else.  Visitors look; they do
not save, compute whole runs or change the server:

  - only the runs given (and their parts: a WoFS run's members, a radar run's regridded
    copy) open; ?session= and ?model= are ignored, and the run picker lists those runs;
  - nothing is written outside the cache folder's public/ and switch/ folders: settings, sessions, saved series and
    tracks, data exports, user fields and the recent-runs list are off;
  - the Figure workspace (figures, scripts, video, batch jobs) and the figure's own code
    are off, as are the tools that work through a whole run (Parcels: trajectories) and
    the pressure-decomposition script;
  - 3D scenes use a quarter of the usual voxel budget, and never a finer stride than
    that allows;
  - at most MAX_SESSIONS visitors have pages open at once (more get a "busy" page; a
    visitor's tabs and the page it is leaving count once), and a page left
    idle for IDLE_MINUTES is closed and frees its memory.

The controls stay in view, grayed out with a note (lock).  The grayed-out controls are for
the visitor; the stops are the checks where the work is done (check_write, check_read,
check_run, check_code).  A client can send its own messages, so run a public server as an
unprivileged user in a sandbox as well (read-only data, a small scratch disk, memory and
CPU limits): see DEVELOPING.md."""

import os
import threading
import time

ACTIVE = False
RUNS = ()  # the runs shown (absolute paths, set by enable)

WHY = "Not in the public demo. Install atmo3d to use this on your own data."
CODE_WHY = "Figure code is not run in the public demo."
# 3D scenes: this share of the usual voxel budget (core.volume3d.voxel_budget)
VOXEL_SHARE = 0.25
MAX_SESSIONS = DEFAULT_SESSIONS = 3
CONNECT_SECONDS = 30  # a quiet page with no event socket open loses its place after this
IDLE_MINUTES = DEFAULT_IDLE = 10.0

_lock = threading.Lock()
_open = {}  # page (session) id -> (visitor, last activity: time.monotonic())


def enable(runs, max_sessions=None, idle_minutes=None):
    """Public mode for `runs` (folders).  max_sessions / idle_minutes: None keeps the
    environment's ATMO3D_PUBLIC_SESSIONS / ATMO3D_PUBLIC_IDLE_MIN, else the defaults."""
    global ACTIVE, RUNS, MAX_SESSIONS, IDLE_MINUTES
    RUNS = tuple(dict.fromkeys(os.path.realpath(os.path.expanduser(r)) for r in runs))
    if not RUNS:
        raise ValueError("public mode needs at least one run")
    MAX_SESSIONS = int(max_sessions if max_sessions is not None else
                       os.environ.get("ATMO3D_PUBLIC_SESSIONS", DEFAULT_SESSIONS))
    IDLE_MINUTES = float(idle_minutes if idle_minutes is not None else
                         os.environ.get("ATMO3D_PUBLIC_IDLE_MIN", DEFAULT_IDLE))
    from .figures.draw import base  # (the figure's own code: never run)
    if check_code not in base.GUARDS:
        base.GUARDS.append(check_code)
    ACTIVE = True


def disable():
    """Back to normal (for the tests: a server stays public once started)."""
    global ACTIVE, RUNS, MAX_SESSIONS, IDLE_MINUTES
    ACTIVE, RUNS = False, ()
    MAX_SESSIONS, IDLE_MINUTES = DEFAULT_SESSIONS, DEFAULT_IDLE
    from .figures.draw import base
    if check_code in base.GUARDS:
        base.GUARDS.remove(check_code)
    with _lock:
        _open.clear()


def start(runs):
    """Public mode for `runs`: the checks on, and the settings that would write or run
    something elsewhere pointed at the cache or off."""
    from . import config
    from .registry import is_run
    if not runs:
        raise SystemExit("atmo3d --public needs the runs to show: atmo3d --public RUN [RUN ...]")
    runs = [config.expand(r) for r in runs]
    for r in runs:
        if not is_run(r):
            raise SystemExit(f"atmo3d --public: no run in {r}")
    enable(runs)
    for name, value in (("figures_dir", config.cache_dir("public", "figures")),
                        ("exports_dir", config.cache_dir("public", "exports")),
                        ("radar_nexrad_dir", config.cache_dir("public", "nexrad")),
                        ("pdecomp_script", ""), ("fields_file", ""),
                        ("allow_writes_to_output", False), ("default_run", runs[0]),
                        ("runs_root", sorted({os.path.dirname(r) for r in runs}))):
        config.override(name, value, "--public")


# ------------------------------------------------------------------ the checks
def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def allowed(path):
    """Whether `path` is one of the runs shown, or inside one (always, when not public)."""
    if not ACTIVE:
        return True
    return bool(path) and any(_inside(os.path.expanduser(str(path)), r) for r in RUNS)


def _cache():
    from . import config
    return config.cache_dir()


def check_write(path):
    """Raise PermissionError for a write outside the cache's public/ and switch/ folders
    (public mode only): the rest of the cache holds the demo run and the shared caches."""
    if ACTIVE:
        path = os.path.abspath(os.path.expanduser(str(path)))
        if not any(_inside(path, os.path.join(_cache(), d)) for d in ("public", "switch")):
            raise PermissionError(WHY)


def check_read(path):
    """Raise PermissionError for reading a file a visitor names that is neither in a run
    shown nor in the cache (public mode only): saved sessions, series, tracks."""
    if ACTIVE and not (allowed(path) or _inside(os.path.abspath(
            os.path.expanduser(str(path))), _cache())):
        raise PermissionError(WHY)


def check_run(path):
    """Raise PermissionError for a run other than those shown (public mode only)."""
    if not allowed(path):
        raise PermissionError(f"{WHY} (This demo shows its own runs only.)")


def check_code():
    """Raise PermissionError where a visitor's own code would run (public mode only)."""
    if ACTIVE:
        raise PermissionError(CODE_WHY)


def check(why=WHY):
    """Raise PermissionError (public mode only): for work the demo does not do at all."""
    if ACTIVE:
        raise PermissionError(why)


# ------------------------------------------------------------------ sessions
# Visitors, not pages, are counted: a visitor moving to another run opens a new page while
# the old one is still being let go (a few seconds), and a second tab is the same person.
# A visitor is a browser (its atmo3d_visitor cookie, set by the page); a page that came
# without one is a visitor of its own.
def open_session(sid, visitor=None):
    """Page `sid` of `visitor` wants to open: True (it is counted) or False (MAX_SESSIONS
    other visitors have pages open)."""
    if not ACTIVE:
        return True
    visitor = visitor or sid
    with _lock:
        others = {v for s, (v, _) in _open.items() if s != sid}
        if visitor not in others and len(others) >= MAX_SESSIONS:
            return False
        _open[sid] = (visitor, time.monotonic())
        return True


def close_session(sid):
    with _lock:
        _open.pop(sid, None)


def touch(sid):
    """The visitor did something on page `sid`."""
    with _lock:
        if sid in _open:
            _open[sid] = (_open[sid][0], time.monotonic())


def idle(sid):
    """Whether page `sid` has had no activity for IDLE_MINUTES (False once closed)."""
    with _lock:
        got = _open.get(sid)
    return got is not None and time.monotonic() - got[1] > IDLE_MINUTES * 60


def open_sessions():
    """Visitors with a page open."""
    with _lock:
        return len({v for v, _ in _open.values()})


def counted(sid):
    """Whether page `sid` holds a visitor's place (opened and not closed)."""
    with _lock:
        return sid in _open


def sweep(watched):
    """Close the pages left idle for IDLE_MINUTES, and after CONNECT_SECONDS those not in
    `watched` (the pages with an event socket: a bot asks for a page and never opens one);
    their ids.  (Pages report no close of their own.)"""
    now, limit = time.monotonic(), IDLE_MINUTES * 60
    with _lock:
        gone = [s for s, (_, last) in _open.items()
                if now - last > (limit if s in watched else min(limit, CONNECT_SECONDS))]
        for s in gone:
            del _open[s]
    return gone
