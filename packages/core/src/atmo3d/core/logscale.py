"""Log colour scales: log10 for positive values; symmetric log for a range that starts below 0
(linear within +-linthresh, log10 beyond).  Exported figure scripts carry this module (figures/draw
MODULES), so it imports nothing from the package."""
import math

import numpy as np

DECADES = 6  # (an automatic log range: at most this many decades)
SYMLOG_DECADES = 3  # (a symmetric one: decades of log on each side of its linear middle)


def thresh(lo, hi):
    """linthresh of a range: SYMLOG_DECADES below the decade above its larger |end| (+-30 -> 0.1)."""
    m = max(abs(lo), abs(hi)) or 1.0
    return 10.0 ** (math.ceil(math.log10(m) - 1e-9) - SYMLOG_DECADES)


def symlog(a, c):
    """a / c within +-c, sign * (1 + log10(|a| / c)) beyond (map.ts logValue is the same)."""
    a = np.asarray(a, np.float64)
    m = np.abs(a) / c
    return np.sign(a) * np.where(m <= 1, m, 1.0 + np.log10(np.maximum(m, 1.0)))


def unsymlog(t, c):
    t = np.asarray(t, np.float64)
    m = np.abs(t)
    return np.sign(t) * c * np.where(m <= 1, m, 10.0 ** (m - 1.0))


def set_range(lo, hi):
    """(lo, hi, linthresh) of a range typed for a log scale: linthresh 0 is a plain log scale,
    which needs 0 < lo < hi (else 3 decades below hi)."""
    if lo < 0:
        return lo, hi, thresh(lo, hi)
    hi = hi if hi > 0 else 1.0
    return lo if 0 < lo < hi else hi * 1e-3, hi, 0.0


def auto_range(a):
    """(lo, hi, linthresh) from values: up to the decade above the largest, down to the decade
    below the 1st percentile of the positive ones; +- the top decade when values go below
    -linthresh (smaller negative ones are noise, as in a mixing ratio)."""
    a = np.asarray(a)
    a = a[np.isfinite(a)]
    if a.size and a.min() < 0:
        c = thresh(float(a.min()), float(a.max()))
        if -a.min() > c:
            top = c * 10.0 ** SYMLOG_DECADES
            return -top, top, c
    a = a[a > 0]
    if not a.size:
        return 0.1, 1.0, 0.0
    top = math.ceil(math.log10(float(a.max())))
    low = math.floor(math.log10(float(np.percentile(a[::max(1, a.size // 200000)], 1.0))))
    return 10.0 ** min(max(low, top - DECADES), top - 1), 10.0 ** top, 0.0


def palette_ends(lo, hi, c):
    """The range a palette is cut for: a diverging one stays white at 0 on a symmetric scale."""
    return (float(symlog(lo, c)), float(symlog(hi, c))) if c else (lo, hi)
