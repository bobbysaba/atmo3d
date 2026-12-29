"""Work that can be stopped and that reports how far it is (reporting, check_cancelled), and
reading ahead over output times (ahead)."""

import threading
from contextlib import contextmanager

import numpy as np

from . import pool

# netCDF/HDF5 is not thread safe: every in-process read goes through this lock.
IO_LOCK = threading.RLock()


class Cancelled(Exception):
    """A read stopped because the job that asked for it no longer wants it (see
    reporting)."""


_hook = threading.local()  # .on: (progress, cancelled) of the reporting() block

# per-thread state that a helper thread working for a job takes over from the job's
# thread (ahead(), a section's layer threads): (capture, restore) pairs, restore(value)
# returning the value it replaced.  core.timing adds its read count here.
CARRIED = []


def carry(fn):
    """fn, made to run on another thread with this thread's CARRIED state (put back
    as it was once fn returns: pool threads are reused)."""
    if not CARRIED:
        return fn
    saved = [(restore, capture()) for capture, restore in CARRIED]

    def g(*a, **k):
        old = [(restore, restore(v)) for restore, v in saved]
        try:
            return fn(*a, **k)
        finally:
            for restore, v in old:
                restore(v)
    return g


@contextmanager
def reporting(progress=None, cancelled=None):
    """Within the block, reads made on this thread (through any run) report
    progress(done, total, what) as they go, the way load_volumes' own argument does,
    with `what` naming the field and, for an ensemble mean, the members read so far
    ("th · 18/36 members").  Once cancelled() is true a read stops at the next field
    or member share and raises Cancelled.  load_volumes' own progress argument hears
    the same reports; its own cancelled argument takes precedence (and it keeps
    returning False when that one cancels)."""
    old = getattr(_hook, "on", None)
    _hook.on = (progress, cancelled)
    try:
        yield
    finally:
        _hook.on = old


def report(done, total, what):
    """Progress to the reporting() block of this thread, if any."""
    on = getattr(_hook, "on", None)
    if on and on[0]:
        on[0](done, total, what)


def _both(a, b):
    def progress(done, total, what):
        a(done, total, what)
        b(done, total, what)
    return progress


def check_cancelled():
    """Raise Cancelled if the reporting() block of this thread was cancelled."""
    on = getattr(_hook, "on", None)
    if on and on[1] and on[1]():
        raise Cancelled()


AHEAD_BYTES = 1024**3  # most that a loop over times reads ahead of its use (ahead_width)


def _use_readers():
    """Whether a small read goes to a reader process: one made by ahead(), or one that
    would wait here for another thread's read while a reader is free."""
    if getattr(_hook, "ahead", False):
        return True
    if not pool.spare():
        return False
    if IO_LOCK.acquire(blocking=False):
        IO_LOCK.release()
        return False
    return True


def ahead_width(run, nbytes=0, cap=8):
    """How many items of a loop over a run's times ahead() works on at once when each
    reads about `nbytes`: most of the readers (pool.width), at most `cap`, and no more
    than read AHEAD_BYTES together (a quarter of the 3D cache if that is less); at
    least 1.  0 (each in turn, on the calling thread) for a run with one worker."""
    workers = int(getattr(run, "workers", 1) or 1)
    if workers <= 1:
        return 0
    room = min(AHEAD_BYTES, int(getattr(run, "cache_bytes", 4 * AHEAD_BYTES)) // 4)
    return max(1, min(int(cap), pool.width(workers), room // max(1, int(nbytes))))


def ahead(fn, items, width):
    """(item, fn(item)) of every item, in order, with fn at work on the next `width`
    items (each on a thread) while the caller uses one: for a loop over output times
    whose reads do not depend on the time before.

    Reads made by fn go to the reader processes even when they are single small levels
    (in this process they would take IO_LOCK in turn and the times would not overlap).
    fn's threads hear the caller's reporting() block.  Closing the generator drops the
    items not started and cancels the reads of those that are (Cancelled, unseen).  An
    exception of fn is raised when its item's turn comes.  width < 1: fn(item) in turn
    on the calling thread, as a plain loop."""
    if width < 1:
        for x in items:
            check_cancelled()
            yield x, fn(x)
        return
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor

    on = getattr(_hook, "on", None)
    err = np.geterr()  # (numpy's error state is each thread's own: the caller's here)
    closed = []

    def stop():
        return bool(closed) or bool(on and on[1] and on[1]())

    @carry
    def work(x):
        _hook.on, _hook.ahead = (on[0] if on else None, stop), True
        check_cancelled()
        with np.errstate(**err):
            return fn(x)

    ex = ThreadPoolExecutor(int(width), thread_name_prefix="atmo3d-ahead")
    items, live = iter(items), deque()

    def fill():
        check_cancelled()
        while len(live) < width:
            try:
                x = next(items)
            except StopIteration:
                return
            live.append((x, ex.submit(work, x)))

    try:
        fill()
        while live:
            x, f = live.popleft()
            r = f.result()
            fill()  # (the next ones start before this one is used)
            yield x, r
    finally:
        closed.append(True)
        ex.shutdown(wait=False, cancel_futures=True)
