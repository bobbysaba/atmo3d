"""The radar map: a sweep drawn on the map's pixels
(atmo3d_radar.ppi), and Fields on a run with no grid, on the
synthetic volumes of tests/synthetic_radar.py."""
import numpy as np
import pytest

import synthetic_radar as S
from atmo3d.api.maps import compute_map
from atmo3d.core.run import MissingAtTime

from atmo3d_radar import beam, ppi  # noqa: E402


@pytest.fixture(scope="module")
def rreg(tmp_path_factory):
    from atmo3d.registry import Registry
    d = tmp_path_factory.mktemp("radar")
    S.write(str(d))
    return Registry(str(d), 0.5, 1)


@pytest.fixture(scope="module")
def rf(rreg):
    return rreg.get()  # (PolarRun, Fields)


def _gate_want(run, t, k, x, y):
    """The analytic reflectivity of the gate under x, y (nearest ray and gate by hand)."""
    sw = run.sweeps(t)
    az = sw.az[k][np.isfinite(sw.az[k])]
    paz = np.degrees(np.arctan2(x, y)) % 360.0
    a = az[np.argmin(np.abs((az - paz + 180.0) % 360.0 - 180.0))]
    _, sg = beam.gate_position(run.ranges, sw.elev[k])
    g = int(np.argmin(np.abs(sg - np.hypot(x, y))))
    return np.nan if g % 7 == 0 else S.refl(a, g, sw.elev[k])


# ------------------------------------------------------------------ the map's pixels
def test_raster_takes_the_nearest_ray_and_gate(rf):
    run, F = rf
    win = ppi.window(run, run.extent, 200)
    x, y, img = ppi.raster(run, run.read_sweep("reflectivity", 0, 1), 0, 1, win)
    assert img.shape == (len(y), len(x))
    rng = np.random.default_rng(1)
    for j, i in zip(rng.integers(0, len(y), 60), rng.integers(0, len(x), 60)):
        s = np.hypot(x[i], y[j])
        if not run.ranges[0] + 0.3 < s < run.ranges[-1] - 0.3:
            continue
        want = _gate_want(run, 0, 1, x[i], y[j])
        assert np.allclose(img[j, i], want, atol=1e-3, equal_nan=True)


def test_raster_is_empty_outside_the_gates(rf):
    run, _ = rf
    win = ppi.window(run, run.extent, 200)
    x, y, img = ppi.raster(run, run.read_sweep("velocity", 0, 0), 0, 0, win)
    X, Y = np.meshgrid(x, y)
    s = np.hypot(X, Y)
    assert np.isnan(img[s > run.ranges[-1] + 0.5]).all()  # (the corners)
    assert np.isnan(img[s < run.ranges[0] - 0.5]).all()  # (over the radar)
    assert np.isfinite(img[(s > run.ranges[0] + 0.5) & (s < run.ranges[-1] - 0.5)]).all()


def test_raster_leaves_a_missing_sector_empty(rf):
    run, _ = rf
    a = run.read_sweep("velocity", 0, 0).copy()
    sw = run.sweeps(0)
    win = ppi.window(run, run.extent, 200)
    # (drop rays 90-150 deg: the index sees the sweep's azimuths only, so fake a sweep)
    keep = ~((sw.az[0] > 90) & (sw.az[0] < 150))
    old = sw.az[0].copy()
    try:
        sw.az[0] = np.concatenate([old[keep], np.full((~keep).sum(), np.nan)])
        ppi._INDEX.clear()
        x, y, img = ppi.raster(run, a[np.r_[np.where(keep)[0], np.where(~keep)[0]]],
                               0, 0, win)
    finally:
        sw.az[0] = old
        ppi._INDEX.clear()
    X, Y = np.meshgrid(x, y)
    paz = np.degrees(np.arctan2(X, Y)) % 360.0
    s = np.hypot(X, Y)
    inner = (s > run.ranges[0] + 1) & (s < run.ranges[-1] - 1)
    assert np.isnan(img[inner & (paz > 105) & (paz < 135)]).all()
    assert np.isfinite(img[inner & (paz > 10) & (paz < 70)]).all()


def test_window_stride_and_clip(rf):
    run, _ = rf
    x0, x1, y0, y1, stride, n = ppi.window(run, (-100, 100, -5, 5), 900)
    e = run.extent[1]
    assert (x0, x1) == (-e, e) and (y0, y1) == (-5, 5)
    assert stride == 1 and n <= 900  # (at most half a gate per pixel: full res)
    assert ppi.window(run, run.extent, 20)[4] > 1  # (coarse: the title says 1/n res)


def test_gate_at(rf):
    run, _ = rf
    g = ppi.gate_at(run, 0, 2, 5.0, 8.0)
    assert g["az"] == 30.5 and g["gate"] == 15 and abs(g["range"] - 9.5) < 1e-9
    assert ppi.gate_at(run, 0, 2, 0.1, 0.1) is None  # (inside the first gate)
    assert ppi.gate_at(run, 1, 2, 5.0, 8.0) is None  # (no third sweep then)


# ------------------------------------------------------------------ Fields, compute_map
def test_fields_on_a_run_with_no_grid(rf):
    run, F = rf
    assert not run.grid and F.ctx["dx"] is None
    assert np.array_equal(F.plane("reflectivity", 0, "sweep", 1),
                          run.read_sweep("reflectivity", 0, 1), equal_nan=True)
    # only pointwise derived fields: no derivatives or columns
    assert all(d.pointwise and not d.column for d in F.defs.values() if d.derived)


def _map(run, F, t, var, k, **kw):
    return dict(compute_map(run, F, t, var, k, "", 0, maxpix=200, **kw)[1])["fill:values"]


def test_compute_map_draws_the_sweep(rf):
    run, F = rf
    vals = _map(run, F, 0, "reflectivity", 2)
    win = run.map_window(run.extent, 200)
    _, _, img = ppi.raster(run, run.read_sweep("reflectivity", 0, 2), 0, 2, win)
    assert vals.shape == img.shape and np.isfinite(img).any()
    assert np.allclose(vals, img, equal_nan=True)
    assert win[4] >= 1


def test_compute_map_sweep_missing_at_a_time(rf):
    with pytest.raises(MissingAtTime):
        _map(*rf, 1, "reflectivity", 2)


def _minus(run, F, t, k, bt, percent=False, pair=None):
    from types import SimpleNamespace
    b = SimpleNamespace(run=run, fields=F)
    head, arrays = compute_map(run, F, t, "reflectivity", k, "", 0, maxpix=200,
                               reference=(b, bt, percent, None), pair=pair)
    return head, dict(arrays)


def test_difference_matches_sweeps_by_elevation(rf):
    """The second volume lacks the middle sweep, so its sweep 1 is the first one's sweep 2: with
    the same field at both times the difference is zero only between those two."""
    run, F = rf
    assert run.matching_level(run, 1, 0, "sweep", 1) == ("sweep", 2)
    assert run.matching_level(run, 0, 1, "height", 2.0) == ("height", 2.0)
    head, arrays = _minus(run, F, 1, 1, 0, pair=((0, 60), None))
    d = arrays["fill:values"]
    assert np.isfinite(d).any() and np.nanmax(np.abs(d)) < 1e-3
    assert arrays["pair:a"].shape == arrays["pair:b"].shape == d.shape
    assert np.allclose(arrays["pair:a"] - arrays["pair:b"], d, atol=1e-6, equal_nan=True)
    assert head["pair"]["t"] == 0 and "A − B" in head["layers"][0]["label"]
    with pytest.raises(MissingAtTime, match="no sweep near 1.3°"):
        _minus(run, F, 0, 1, 1)


def test_difference_takes_the_nearest_of_repeated_sweeps(rf, monkeypatch):
    run, _ = rf
    from types import SimpleNamespace
    tables = {0: SimpleNamespace(elev=np.array([0.50, 0.52, 0.9])),  # (a low sweep scanned twice)
              1: SimpleNamespace(elev=np.array([0.51, 0.49, 0.9]))}
    monkeypatch.setattr(run, "sweeps", lambda t: tables[t])
    assert [run.matching_level(run, 0, 1, "sweep", k)[1] for k in range(3)] == [0, 1, 2]


def test_replaced_sweep_geometry(rf):
    run, _ = rf
    win = ppi.window(run, run.extent, 100)
    first = ppi.index(run, 0, 0, win)
    sw = run.sweeps(0)
    original = sw.az[0].copy()
    try:
        sw.az[0] = original + 0.1
        assert ppi.index(run, 0, 0, win) is not first
    finally:
        sw.az[0] = original
    assert ppi.index(run, 0, 0, win) is first
