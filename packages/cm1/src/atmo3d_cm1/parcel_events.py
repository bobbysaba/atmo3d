"""Full-record CM1 parcel diagnostics in model seconds and grid coordinates."""
import numpy as np
import pandas as pd

from . import parcels as P


METHOD = ("First arrival from strictly below (rising, residence ≥ level) or above "
          "(falling, residence ≤ level). Starting on the level is not a crossing. "
          "Linear between adjacent finite samples only. Missing intervals and periodic "
          "plane wraps are excluded. Residence sums all visits. Origins use the first "
          "complete position. Displacement sums observed shortest-image steps. "
          "Extrema use finite samples. Eligibility requires one observed interval. "
          "No observed intervals gives missing residence. Composite and budget means "
          "count finite contributors at each time.")


def events(times, values, level, rising=True, period=None):
    """Return one row per trajectory. An unobserved duration differs from zero."""
    t = np.asarray(times, float)
    a = np.asarray(values, float)
    if not np.isfinite(level) or not np.all(np.isfinite(t)) or np.any(np.diff(t) <= 0):
        raise ValueError("Use a finite level and increasing sample times")
    valid = np.isfinite(a)
    d = np.where(valid, a, np.nan) - level
    if not rising:
        d = -d
    left, right = d[:-1], d[1:]
    ok = valid[:-1] & valid[1:]
    if period:
        ok &= np.abs(right - left) <= period / 2
    enter = ok & (left < 0) & (right >= 0)
    leave = ok & (left >= 0) & (right < 0)
    fraction = np.divide(-left, right - left, where=enter | leave, out=np.zeros_like(left))
    dt = np.diff(t)[:, None]
    inside = np.where(enter, 1 - fraction, np.where(leave, fraction, ok & (left >= 0)))
    first = np.min(np.where(enter, t[:-1, None] + dt * fraction, np.inf),
                   axis=0, initial=np.inf)
    return pd.DataFrame(dict(
        samples=valid.sum(0), intervals=ok.sum(0),
        minimum=np.where(valid.any(0), np.where(valid, a, np.inf).min(0), np.nan),
        maximum=np.where(valid.any(0), np.where(valid, a, -np.inf).max(0), np.nan),
        crossings=enter.sum(0), first_s=np.where(np.isfinite(first), first, np.nan),
        observed_s=(ok * dt).sum(0),
        residence_s=np.where(ok.any(0), (inside * dt).sum(0), np.nan)))


def positions(times, tr, periods):
    xyz = np.stack([tr[k] for k in P.POS]).astype(float)
    good = np.isfinite(xyz).all(0)
    i = good.argmax(0)
    pairs = good[1:] & good[:-1]
    data = dict(origin_s=np.where(good.any(0), times[i], np.nan),
                position_steps=pairs.sum(0))
    for axis, a, length in zip(P.POS, xyz, (*periods, None)):
        data[f"origin_{axis}_km"] = np.where(good.any(0), a[i, np.arange(len(i))], np.nan)
        delta = np.where(pairs, np.diff(a, axis=0), 0.)
        if length:
            delta -= length * np.rint(delta / length)
        data[f"d{axis}_km"] = np.where(pairs.any(0), delta.sum(0), np.nan)
    return pd.DataFrame(data)


def mean_count(a):
    ok = np.isfinite(a)
    n = ok.sum(-1)
    total = np.where(ok, a, 0.).sum(-1, dtype=float)
    return np.divide(total, n, where=n > 0, out=np.full(n.shape, np.nan)), n


def composite(times, a, first, lags, period=None):
    """Exact samples need no neighbours. Never interpolate through a gap or seam."""
    t = np.asarray(times, float)
    cols = np.flatnonzero(np.isfinite(first))
    rows = []
    for lag in lags:
        q = np.asarray(first)[cols] + lag
        j = np.searchsorted(t, q).clip(0, len(t) - 1)
        i = np.where(t[j] == q, j, np.maximum(j - 1, 0))
        x, y = a[i, cols].astype(float), a[j, cols].astype(float)
        valid = (q >= t[0]) & (q <= t[-1]) & np.isfinite(x) & np.isfinite(y)
        if period:
            valid &= np.abs(y - x) <= period / 2
        f = np.divide(q - t[i], t[j] - t[i], where=i != j, out=np.zeros_like(q))
        mean, n = mean_count(np.where(valid, x + (y - x) * f, np.nan))
        rows.append((lag, float(mean), int(n)))
    return pd.DataFrame(rows, columns=["lag_s", "mean", "eligible"])


def analyze(pf, groups, periods, variable, level, direction, response, step):
    """First group is active. Other layers contribute only to budget comparisons."""
    name, layer, ps = groups[0]
    t = np.asarray(pf.times, float)
    lengths = dict(zip("xy", periods))
    tr = pf.trajectories(ps, dict.fromkeys((*P.POS, variable, response)))
    # Bound temporary arrays independently of membership and the drawing budgets.
    block = max(1, 500_000 // len(t))
    parts = []
    for start in range(0, len(ps), block):
        sl = slice(start, start + block)
        metrics = events(t, tr[variable][:, sl], level, direction == "Rising",
                         lengths.get(variable))
        coords = {k: tr[k][:, sl] for k in P.POS}
        parts.append(metrics.join(positions(t, coords, periods)))
    table = pd.concat(parts, ignore_index=True)
    table.insert(0, "parcel", ps.ids + 1)
    aligned = composite(t, tr[response], table.first_s.to_numpy(),
                        np.arange(-10, 11) * step, lengths.get(response))
    budget = []
    if pf.has_budget():
        for group, gid, members in groups:
            rates = pf.trajectories(members, P.BUDGET)
            for term in P.BUDGET:
                mean, n = mean_count(rates[term])
                budget.append(pd.DataFrame(dict(group=group, layer=gid, size=len(members),
                                                time_s=t, term=term, unit=pf.units(term),
                                                mean=mean, eligible=n)))
    meta = dict(method=METHOD, group=name, layer=layer, population=len(ps),
                parcel="One-based CM1 parcel number", frame="Grid (km), z above sea level",
                time="Model seconds, lag relative to first crossing, durations in seconds",
                budgets="All sets including hidden, by model time" if budget else None,
                variable=variable, unit=pf.units(variable) or "1", level=level,
                direction=direction, response=response, response_unit=pf.units(response) or "1",
                lag_step_s=step, start_s=float(t[0]), end_s=float(t[-1]),
                eligible=int((table.intervals > 0).sum()), crossed=int(table.first_s.count()),
                origins=int(table.origin_s.count()), displacement=int((table.position_steps > 0).sum()),
                extrema=int((table.samples > 0).sum()), periods_km=periods)
    return meta, table, aligned, pd.concat(budget, ignore_index=True) if budget else None
