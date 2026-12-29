"""Quantities computed from a volume's sweeps, each by a published method:

  azimuthal_shear  local linear least-squares derivative of the dealiased radial velocity
                   (LLSD: Smith and Elmore 2004; as Mahalik et al. 2019, Wea. Forecasting,
                   doi:10.1175/WAF-D-18-0095.1: a 3 x 3 median filter, then a plane fitted
                   to a kernel 2500 m across by 750 m along the beam, uniform weights, at
                   least 3 rays by 3 gates and at most 51 rays).  Positive: cyclonic in the
                   northern hemisphere; a solid-body vortex has twice this vorticity.
  specific_phase   KDP: half the slope of a line fitted to the differential phase along the
                   beam, over 9 gates of 250 m where reflectivity is 40 dBZ or more and 25
                   elsewhere, only where the correlation coefficient is over 0.90 (NWS
                   Warning Decision Training Division, Dual-Polarization Radar Principles
                   and System Operations, lesson on KDP).  The WSR-88D smooths the phase
                   first, with filters whose lengths that text and FMH-11 do not give: not
                   done here, so this KDP is noisier than the NWS product.
  columns          echo_top: the height where reflectivity falls to 18.5 dBZ, linear in
                   elevation between the highest sweep reaching it and the next, and the
                   top of the beam where there is no value above (Lakshmanan et al. 2013,
                   Wea. Forecasting 28).
                   vil: liquid water 3.44e-6 Z^(4/7) kg/m3 of the mean Z of each two sweeps
                   over the depth between their beams (Greene and Clark 1972), the lowest
                   sweep's value down to the ground; Z at most 56 dBZ and VIL at most
                   80 kg/m2, as the WSR-88D's (FMH-11 Part C, 3.2.5).
                   vil_density: vil over echo_top (Amburn and Wolf 1997).
  wind_profile     velocity azimuth display (Browning and Wexler 1968) with the WSR-88D's
                   choices (FMH-11 Part C, 3.2.1): at each height the sweep whose slant
                   range there is nearest 30 km, a sine fitted, outliers beyond the RMS
                   difference on the side of zero velocity dropped, fitted again; kept with
                   25 degrees of azimuth or more, RMS at most 5 m/s and symmetry (the fit's
                   mean) at most 7 m/s.

Heights are km above the radar.  Sweeps that repeat an elevation (SAILS) count once in the
columns: the first of them.
"""
import math

import numba
import numpy as np

from . import beam
from .ppi import GAP_RAYS, _nearest_ray

WIDTH, DEPTH = 2.5, 0.75  # km: the shear kernel, across and along the beam
MAX_RAYS = 51
KDP_HALF = 1.0, 3.0  # km to each side of the gate: heavy (KDP_DBZ or more) and light echo
KDP_DBZ, KDP_RHO, WEATHER_RHO = 40.0, 0.90, 0.85  # (over WEATHER_RHO a gate enters a fit)
ECHO_TOP_DBZ = 18.5
LWC, MAX_DBZ, MAX_VIL = 3.44e-6, 56.0, 80.0
SAME_ELEVATION = 0.1  # deg
VAD_RANGE, VAD_STEP = 30.0, 0.3048  # km: slant range; heights every 1000 ft
VAD_AZIMUTHS, VAD_RMS, VAD_SYMMETRY = 25, 5.0, 7.0  # degrees sampled; m/s


@numba.njit(cache=True)
def _median3(v, closed):
    """The 3 x 3 median filter: NaN where fewer than five of the eight neighbours have data."""
    nr, ng = v.shape
    out = np.full((nr, ng), np.nan, np.float32)
    near = np.empty(9)
    for j in range(nr):
        for i in range(ng):
            n = 0
            for dj in range(-1, 2):
                jj = j + dj
                if jj < 0 or jj >= nr:
                    if not closed:
                        continue
                    jj %= nr
                for ii in range(max(i - 1, 0), min(i + 2, ng)):
                    x = v[jj, ii]
                    if x == x:
                        near[n] = x
                        n += 1
            if n - (1 if v[j, i] == v[j, i] else 0) >= 5:
                out[j, i] = np.median(near[:n])
    return out


@numba.njit(cache=True)
def _llsd(v, az, r, spacing, closed, half_width, half_gates, half_rays):
    """d(v)/d(azimuthal distance) (per unit of r) at each gate of v, NaN where v is; r: the
    gates' distance from the beam's axis of rotation, az and spacing in radians."""
    nr, ng = v.shape
    out = np.full((nr, ng), np.nan, np.float32)
    for i in range(ng):
        n = min(max(int(half_width / max(r[i] * spacing, 1e-9)), 1), half_rays, (nr - 1) // 2)
        g0, g1 = max(i - half_gates, 0), min(i + half_gates + 1, ng)
        for j in range(nr):
            if v[j, i] != v[j, i]:
                continue
            s = sx = sy = sxx = syy = sxy = su = sxu = syu = 0.0
            rays = 0
            gates = 0  # (a bit for each gate of the kernel with data)
            for dj in range(-n, n + 1):
                jj = j + dj
                if jj < 0 or jj >= nr:
                    if not closed:
                        continue
                    jj %= nr
                a = az[jj] - az[j]
                if a > math.pi:
                    a -= 2 * math.pi
                elif a < -math.pi:
                    a += 2 * math.pi
                if abs(a - dj * spacing) > GAP_RAYS * spacing:
                    continue  # (across a sector the sweep lacks)
                some = False
                for ii in range(g0, g1):
                    u = v[jj, ii]
                    if u != u:
                        continue
                    x, y = r[ii] * a, r[ii] - r[i]
                    s += 1.0
                    sx += x
                    sy += y
                    sxx += x * x
                    syy += y * y
                    sxy += x * y
                    su += u
                    sxu += x * u
                    syu += y * u
                    gates |= 1 << (ii - g0)
                    some = True
                rays += some
            count = 0
            while gates:
                count += gates & 1
                gates >>= 1
            if rays < 3 or count < 3:
                continue
            xx, yy, xy = sxx - sx * sx / s, syy - sy * sy / s, sxy - sx * sy / s
            xu, yu = sxu - sx * su / s, syu - sy * su / s
            det = xx * yy - xy * xy
            if det > 1e-9 * xx * yy:
                out[j, i] = (xu * yy - yu * xy) / det
    return out


def azimuthal_shear(v, az, ranges, elev, rays=None):
    """Azimuthal shear (1/s) of sweep v (rays, gates; m/s, dealiased, rays by azimuth and
    NaN padding after them): az (deg), ranges (km), elev (deg)."""
    v = np.ascontiguousarray(v, np.float32)
    out = np.full(v.shape, np.nan, np.float32)
    n = int(np.isfinite(az).sum()) if rays is None else rays
    if n < 3 or len(ranges) < 3 or not np.isfinite(v).any():
        return out
    a = np.radians(np.asarray(az[:n], np.float64))
    spacing = float(np.median(np.diff(a)))
    closed = bool(a[0] + 2 * np.pi - a[-1] <= GAP_RAYS * spacing)
    r = np.asarray(ranges, np.float64) * math.cos(math.radians(float(elev)))
    dr = float(np.median(np.diff(ranges)))
    half_gates = max(1, int(round((DEPTH / dr - 1) / 2)))
    per_km = _llsd(_median3(v[:n], closed), a, r, spacing, closed, WIDTH / 2, half_gates,
                   MAX_RAYS // 2)
    out[:n] = per_km / 1000.0
    return out


def shear_volume(vol, sweeps, ranges):
    """azimuthal_shear of every sweep of dealiased velocity vol (sweeps, rays, gates)."""
    return np.stack([azimuthal_shear(vol[k], sweeps.az[k], ranges, sweeps.elev[k])
                     for k in range(len(vol))])


@numba.njit(cache=True)
def _half_slope(phase, ok, heavy, near, far, dr):
    nr, ng = phase.shape
    out = np.full((nr, ng), np.nan, np.float32)
    for j in range(nr):
        for i in range(ng):
            if not ok[j, i]:
                continue
            half = near if heavy[j, i] else far
            g0, g1 = max(i - half, 0), min(i + half + 1, ng)
            c = s = 0.0
            for g in range(g0, g1):
                p = phase[j, g]
                if p == p:
                    c += math.cos(math.radians(p))
                    s += math.sin(math.radians(p))
            mean = math.degrees(math.atan2(s, c))  # (the phase unwrapped about the window's mean)
            n = sx = sp = sxx = sxp = 0.0
            for g in range(g0, g1):
                p = phase[j, g]
                if p == p:
                    p = (p - mean + 180.0) % 360.0 - 180.0
                    x = (g - i) * dr
                    n += 1.0
                    sx += x
                    sp += p
                    sxx += x * x
                    sxp += x * p
            if n > half:  # (half the window or more)
                out[j, i] = 0.5 * (sxp - sx * sp / n) / (sxx - sx * sx / n)
    return out


def specific_phase(phase, rho, dbz, ranges):
    """KDP (deg/km) of a sweep or volume (..., rays, gates) of differential phase (deg),
    correlation coefficient and reflectivity (dBZ)."""
    dr = float(np.median(np.diff(ranges)))
    near, far = (max(2, int(round(h / dr))) for h in KDP_HALF)
    flat = (-1, phase.shape[-1])
    with np.errstate(invalid="ignore"):
        p = np.where(rho > WEATHER_RHO, phase, np.nan).reshape(flat).astype(np.float64)
        ok = ((rho > KDP_RHO) & np.isfinite(phase)).reshape(flat)
        heavy = (dbz >= KDP_DBZ).reshape(flat)
    return _half_slope(p, ok, heavy, near, far, dr).reshape(phase.shape)


def height_at(s, elev):
    """Height (km) of the beam at elevation elev (deg) over ground distance s (km): the
    inverse of beam.gate_position's ground distance."""
    th, phi = np.radians(elev), np.asarray(s, np.float64) / beam.R_EFF
    return beam.R_EFF * (np.cos(th) / np.cos(th + phi) - 1.0)


def columns(refl, sweeps, ranges):
    """(echo_top km, vil kg/m2, vil_density g/m3) of reflectivity refl (sweeps, rays,
    gates; dBZ), each on the lowest sweep's rays and gates: the column over each gate."""
    keep = []
    for k in range(len(sweeps)):
        if np.isfinite(sweeps.az[k]).sum() >= 2 and (
                not keep or sweeps.elev[k] - sweeps.elev[keep[-1]] > SAME_ELEVATION):
            keep.append(k)
    shape = refl.shape[1:]
    top, vil = np.full(shape, np.nan), np.zeros(shape)
    if not keep:
        return tuple(np.full(shape, np.nan, np.float32) for _ in range(3))
    az0 = sweeps.az[keep[0]]
    n0 = int(np.isfinite(az0).sum())
    _, s0 = beam.gate_position(ranges, float(sweeps.elev[keep[0]]))
    echo = np.zeros(shape, bool)
    below_z, below_h = np.zeros(shape), np.zeros(shape)  # (the last sweep with a gate there)
    below_dbz = np.full(shape, np.nan)
    below_e = np.zeros(shape)
    seen = np.zeros(shape, bool)
    half = beam.BEAMWIDTH / 2

    def settle(reach, dbz, elev):
        """The echo top where the sweep below reaches the threshold and this one does not."""
        hit = reach & (below_dbz >= ECHO_TOP_DBZ) & ~(dbz >= ECHO_TOP_DBZ)
        with np.errstate(invalid="ignore", divide="ignore"):
            e = below_e + (below_dbz - ECHO_TOP_DBZ) * (elev - below_e) / (below_dbz - dbz)
        e = np.where(np.isfinite(dbz), e, np.minimum(below_e + half, elev))
        top[hit] = height_at(np.broadcast_to(s0, shape)[hit], e[hit])

    for k in keep:
        elev, n = float(sweeps.elev[k]), int(np.isfinite(sweeps.az[k]).sum())
        a = sweeps.az[k][:n]
        ray, off = _nearest_ray(a, az0[:n0])
        spacing = float(np.median(np.diff(a))) if n > 2 else 360.0 / n
        _, sg = beam.gate_position(ranges, elev)
        gate = np.clip(np.searchsorted(0.5 * (sg[1:] + sg[:-1]), s0), 0, len(sg) - 1)
        inside = (s0 >= sg[0] - 0.5 * (sg[1] - sg[0])) & (s0 <= sg[-1] + 0.5 * (sg[-1] - sg[-2]))
        reach = np.zeros(shape, bool)
        reach[:n0] = (off <= GAP_RAYS * spacing)[:, None] & inside[None, :]
        dbz = np.full(shape, np.nan)
        dbz[:n0] = refl[k][ray[:, None], gate[None, :]]
        dbz[~reach] = np.nan
        settle(reach & seen, dbz, elev)
        z = np.where(np.isfinite(dbz), 10.0 ** (np.minimum(dbz, MAX_DBZ) / 10.0), 0.0)
        h = np.broadcast_to(height_at(s0, elev), shape)
        depth = 1000.0 * np.where(seen, h - below_h, np.maximum(h, 0.0))
        mean = np.where(seen, 0.5 * (z + below_z), z)
        vil += np.where(reach, LWC * mean ** (4.0 / 7.0) * depth, 0.0)
        echo |= np.isfinite(dbz)
        for old, new in ((below_z, z), (below_h, h), (below_dbz, dbz), (below_e, elev)):
            np.copyto(old, new, where=reach)
        seen |= reach
    settle(seen, np.full(shape, np.nan), 90.0)  # (still over the threshold at the last sweep)
    vil = np.where(echo, np.minimum(vil, MAX_VIL), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        density = np.where(top > 0, vil / top, np.nan)  # (kg/m2 over km: g/m3)
    return tuple(x.astype(np.float32) for x in (top, vil, density))


def fit_wind(v, az, elev):
    """The VAD fit of radial velocities v (m/s) at azimuths az, elevation elev (deg):
    dict(u, v, rms, symmetry, azimuths, ok), or None with too few to fit.  ok: it passes the
    WSR-88D's tests."""
    good = np.isfinite(v) & np.isfinite(az)
    v, a = np.asarray(v, np.float64)[good], np.asarray(az, np.float64)[good]

    def fit(v, a):
        th = np.radians(a)
        M = np.column_stack([np.ones_like(th), np.sin(th), np.cos(th)])
        c, _, rank, _ = np.linalg.lstsq(M, v, rcond=None)
        wave = M @ c
        return c, wave, float(np.sqrt(np.mean((v - wave) ** 2))), rank

    def sampled(a):
        return len(np.unique(np.floor(a)))

    if sampled(a) < VAD_AZIMUTHS:
        return None
    c, wave, rms, rank = fit(v, a)
    # (outliers toward zero velocity: ground clutter and the like pull the fit that way)
    off = (np.abs(v - wave) > rms) & (np.abs(v) < np.abs(wave))
    v, a = v[~off], a[~off]
    if sampled(a) < VAD_AZIMUTHS:
        return None
    c, wave, rms, rank = fit(v, a)
    if rank < 3:
        return None
    cos = math.cos(math.radians(elev))
    return dict(u=float(c[1] / cos), v=float(c[2] / cos), rms=rms, symmetry=float(abs(c[0])),
                azimuths=sampled(a), ok=rms <= VAD_RMS and abs(c[0]) <= VAD_SYMMETRY)


def wind_profile(sweep, sweeps, ranges, top=12.0):
    """[dict(z, range, elev, fit)] every VAD_STEP km up to top: fit_wind (or None) of the
    sweep whose beam is at height z nearest VAD_RANGE km out.  sweep(k): sweep k's dealiased
    velocity (rays, gates)."""
    out, ks = [], [k for k in range(len(sweeps)) if np.isfinite(sweeps.elev[k])]
    if not ks or len(ranges) < 2:
        return out
    beams = {k: beam.gate_position(ranges, float(sweeps.elev[k]))[0] for k in ks}
    for z in np.arange(1, int(top / VAD_STEP) + 1) * VAD_STEP:
        best = None
        for k in ks:
            h = beams[k]
            if not h[0] <= z <= h[-1]:
                continue
            g = int(np.argmin(np.abs(h - z)))
            off = abs(float(ranges[g]) - VAD_RANGE)
            if best is None or off < best[0]:
                best = off, k, g
        if best is None:
            continue
        _, k, g = best
        out.append(dict(z=float(z), range=float(ranges[g]), elev=float(sweeps.elev[k]),
                        fit=fit_wind(np.asarray(sweep(k))[:, g], sweeps.az[k], float(sweeps.elev[k]))))
    return out
