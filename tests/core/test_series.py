"""Series: a field reduced over a region at every time (domain, storm disc, 3D box), the cache,
and saving / loading in every format."""
import os

import numpy as np
import pytest

from atmo3d import config
from atmo3d.core import series as S, track as trk


def compute(run, F, field, reduce="max", region="domain", vmode="height", z=1.0,
            layer=(0.0, 10.0), radius=5.0, centers=None):
    """(recipe, dataset) of a series over every output, from the cache where it can be."""
    r = S.normalize(dict(field=field, vmode=vmode, z=z, z0=layer[0], z1=layer[1], region=region,
                         radius=radius, offset=(0.0, 0.0), reduce=reduce))
    ds, skipped = S.compute(run, F, r, S.cached(run, r, centers=centers), centers)
    assert region == "track" or not skipped
    return r, ds


@pytest.fixture
def tracked(reg):
    """(run, Fields, the run's own storm track)."""
    run, F = reg.get()
    return run, F, trk.load(run, config.find_track(run.path))


def test_domain_min_matches_the_map(reg):
    run, F = reg.get()
    _, ds = compute(run, F, "thpert", "min")
    assert int(ds.computed.sum()) == len(run.times)
    t = 4
    ref = float(np.nanmin(F.plane("thpert", t, "height", 1.0)))
    assert abs(ds.value.values[t] - ref) < 1e-3


def test_derivative_series_match_the_map(reg):
    """A field derivative is taken before the reduction, with the points just outside
    the region, so a box or a layer gives the map's values (horizontal divergence too)."""
    run, F = reg.get()
    t = 4
    _, ds = compute(run, F, "ddz.winterp", "max", z=2.0)
    ref = float(np.nanmax(F.plane("ddz.winterp", t, "height", 2.0)))
    assert abs(ds.value.values[t] - ref) < 1e-4 * abs(ref)
    w = F.plane("winterp", t, "height", 3.0)
    j, i = np.unravel_index(np.nanargmax(w), w.shape)
    x, y = float(run.xh[i]), float(run.yh[j])
    box = (x - 7.3, x + 6.1, y - 5.2, y + 8.4)
    for field, vmode, how in (("gradh.thpert", "height", "max"),
                              ("ddx.thpert", "height", "mean"),
                              ("ddy.winterp", "layer", "max"), ("ddz.winterp", "layer", "min"),
                              ("hdiv", "height", "min"), ("bgen_x", "layer", "max")):
        r = S.normalize(dict(field=field, vmode=vmode, z=1.0, z0=0.0, z1=3.0, region="box",
                             box=box, reduce=how))
        ds, skipped = S.compute(run, F, r, S.empty(run, r), times=[t], workers=1)
        assert not skipped
        i0, i1, j0, j1 = S.region_at(run, r, None)[:4]
        if vmode == "height":
            a = F.plane(field, t, "height", 1.0)[j0:j1, i0:i1]
        else:
            a = np.stack([F.plane(field, t, "level", k)[j0:j1, i0:i1]
                          for k in S.levels(run, r)])
            prof = np.array([{"max": np.nanmax, "min": np.nanmin}[how](b) for b in a])
            assert np.allclose(ds.profile.values[t], prof, rtol=1e-5, atol=1e-7)
        ref = {"max": np.nanmax, "min": np.nanmin, "mean": np.nanmean}[how](a)
        assert abs(ds.value.values[t] - ref) <= 1e-5 * max(abs(ref), 1e-3), field


def test_layer_mean_and_percentile_and_memory_bound(reg, monkeypatch):
    """A layer's overall mean (a running sum, no values kept) and percentile give
    numpy's over the box's levels; with room for one task, one worker computes them
    all; a column field on its whole layer is sized as more than a height's planes."""
    run, F = reg.get()
    box = (float(run.xh[5]), float(run.xh[30]), float(run.yh[8]), float(run.yh[40]))
    for how in ("mean", "pct"):
        r = S.normalize(dict(field="thpert", vmode="layer", z0=0.0, z1=4.0,
                             region="box", box=box, reduce=how, pct=90.0))
        ds, skipped = S.compute(run, F, r, S.empty(run, r), times=[2, 4], workers=1)
        assert not skipped
        i0, i1, j0, j1 = S.region_at(run, r, None)[:4]
        for t in (2, 4):
            a = np.stack([F.plane("thpert", t, "level", k)[j0:j1, i0:i1]
                          for k in S.levels(run, r)])
            ref = np.nanmean(a) if how == "mean" else np.nanpercentile(a, 90.0)
            assert abs(ds.value.values[t] - ref) <= 1e-5 * max(abs(ref), 1e-3), how
    seen = []
    monkeypatch.setattr(S, "worker_room", lambda run: 1)
    from atmo3d.core import pool as P
    real = P.spread

    def spread(ex, fn, items, width):
        seen.append(width)
        return real(ex, fn, items, width)

    monkeypatch.setattr(P, "spread", spread)
    r = S.normalize(dict(field="thpert", vmode="height", z=1.0, region="domain",
                         reduce="max"))
    ds, skipped = S.compute(run, F, r, S.empty(run, r), times=[1, 2, 3], workers=3)
    assert not skipped and seen == [1] and int(ds.computed.sum()) == 3
    plane = dict(halo=(0, 40, 0, 40), natives={"th": (None, 1.0, 3)}, vmode="height")
    col = dict(plane, column=([0, 1, 2, 3, 4, 5], None, None, None), vmode="2d")
    assert S.task_bytes(col) > S.task_bytes(plane) == S.RAW_PLANES * 4 * 40 * 40


def test_column_field_series_match_the_map(reg):
    """Column fields (and a horizontal derivative of one) reduced over the domain and a
    box give the map's values."""
    run, F = reg.get()
    t = 4
    a = F.plane("uh25", t)
    j, i = np.unravel_index(np.nanargmax(a), a.shape)
    x, y = float(run.xh[i]), float(run.yh[j])
    box = (x - 7.3, x + 6.1, y - 5.2, y + 8.4)
    for field, region, how in (("uh25", "domain", "max"), ("uh25", "box", "mean"),
                               ("uh01", "box", "min"), ("srh01", "box", "max"),
                               ("shear06", "domain", "pct"), ("gradh.uh25", "box", "max"),
                               ("srh03", "box", "max"), ("shear06", "domain", "mean"),
                               ("sbcin", "box", "min"), ("stp", "box", "max"),
                               ("ddx.mucape", "box", "max")):
        r = S.normalize(dict(field=field, vmode="2d", region=region, box=box,
                             reduce=how, pct=90.0))
        ds, skipped = S.compute(run, F, r, S.empty(run, r), times=[t], workers=1)
        assert not skipped, field
        i0, i1, j0, j1 = S.region_at(run, r, None)[:4]
        b = F.plane(field, t)[j0:j1, i0:i1]
        ref = {"max": np.nanmax, "min": np.nanmin, "mean": np.nanmean,
               "pct": lambda v: np.nanpercentile(v, 90.0)}[how](b)
        assert abs(ds.value.values[t] - ref) <= 1e-4 * max(abs(ref), 1e-3), field
        if how == "max":
            assert ds.x_km.values[t] == run.xh[i0 + np.nanargmax(b) % (i1 - i0)], field


def test_vorticity_tendency_series_match_the_map(reg):
    """Fields whose inputs are derivatives (ζ ∂w/∂z, tilting, Okubo–Weiss), and a
    derivative of one, give the map's values over a box, at a height and in a layer."""
    run, F = reg.get()
    t = 4
    w = F.plane("winterp", t, "height", 3.0)
    j, i = np.unravel_index(np.nanargmax(w), w.shape)
    x, y = float(run.xh[i]), float(run.yh[j])
    box = (x - 7.3, x + 6.1, y - 5.2, y + 8.4)
    for field, vmode, how in (("zstretch", "height", "max"), ("ztilt", "layer", "min"),
                              ("okubo", "height", "mean"), ("ddz.ztend", "layer", "max")):
        r = S.normalize(dict(field=field, vmode=vmode, z=1.0, z0=0.0, z1=3.0, region="box",
                             box=box, reduce=how))
        ds, skipped = S.compute(run, F, r, S.empty(run, r), times=[t], workers=1)
        assert not skipped, field
        i0, i1, j0, j1 = S.region_at(run, r, None)[:4]
        if vmode == "height":
            a = F.plane(field, t, "height", 1.0)[j0:j1, i0:i1]
        else:
            a = np.stack([F.plane(field, t, "level", k)[j0:j1, i0:i1]
                          for k in S.levels(run, r)])
            prof = np.array([{"max": np.nanmax, "min": np.nanmin}[how](b) for b in a])
            assert np.allclose(ds.profile.values[t], prof, rtol=1e-5, atol=1e-7), field
        ref = {"max": np.nanmax, "min": np.nanmin, "mean": np.nanmean}[how](a)
        # (ζ ∇·V: ∂u/∂x from differences of ~20 m/s winds in float32, interpolated to
        # the height before (series) or after (map) differencing: ~2e-5 apart)
        tol = 5e-5 if field == "zstretch" else 1e-5
        assert abs(ds.value.values[t] - ref) <= tol * max(abs(ref), 1e-3), field


def test_a_computed_series_is_read_from_the_cache(reg):
    run, F = reg.get()
    r, ds = compute(run, F, "thpert", "min")
    again = S.cached(run, r)
    assert int(again.computed.sum()) == len(run.times)
    np.testing.assert_array_equal(again.value.values, ds.value.values)


def test_storm_disc_and_layer(tracked):
    run, F, fixes = tracked
    centers = S.track_centers(fixes, len(run.times))
    r, ds = compute(run, F, "winterp", "max", "track", "layer", centers=centers)
    n = int(ds.computed.sum())
    assert n == len(fixes)
    ok = np.flatnonzero(ds.computed.values == 1)
    tt = ok[len(ok) // 2]
    assert abs(np.nanmax(ds.profile.values[tt]) - ds.value.values[tt]) < 1e-6
    cx, cy = ds.center_x_km.values[tt], ds.center_y_km.values[tt]
    assert np.hypot(ds.x_km.values[tt] - cx, ds.y_km.values[tt] - cy) <= 5.0 + 1e-6
    # moving one fix invalidates only that time
    k = sorted(fixes)[3]
    fixes = {**fixes, k: dict(fixes[k], x=fixes[k]["x"] + 1.0)}
    moved = S.cached(run, r, centers=S.track_centers(fixes, len(run.times)))
    assert int(moved.computed.sum()) == n - 1


@pytest.mark.parametrize("ext", [".nc", ".csv", ".txt", ".pkl"])
def test_save_and_load(tracked, tmp_path, ext):
    run, F, fixes = tracked
    r, ds = compute(run, F, "winterp", "max", "track", "layer",
                    centers=S.track_centers(fixes, len(run.times)))
    ok = np.flatnonzero(ds.computed.values == 1)
    path = S.save(ds, str(tmp_path / ("wmax" + ext)))
    assert os.path.exists(path)
    back, recipe, _ = S.load(run, path, F)
    assert recipe == r
    assert np.allclose(ds.value.values[ok], back.value.values[ok], rtol=1e-5, equal_nan=True)


def test_store_from_threads_leaves_one_file(reg, tmp_path, monkeypatch, capfd):
    """Each write has its own temporary name, and HDF5 prints nothing off the main thread."""
    import threading
    import xarray as xr
    from atmo3d.core.run import temp_name
    assert temp_name("x") != temp_name("x") and temp_name("x", ".npz").endswith(".npz")
    monkeypatch.setattr(S, "CACHE_DIR", str(tmp_path))
    ds = xr.Dataset({"a": ("t", np.arange(3.0))})
    run = reg.get()[0]
    S.store(run, dict(field="w"), ds)  # (netCDF set up on this thread first)
    capfd.readouterr()
    ts = [threading.Thread(target=S.store, args=(run, dict(field="w"), ds))
          for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(os.listdir(tmp_path)) == 1
    assert "HDF5-DIAG" not in capfd.readouterr().err


def test_store_failure_leaves_no_temporary_file(reg, tmp_path, monkeypatch):
    class Bad:
        def to_netcdf(self, path):
            raise RuntimeError("NetCDF: HDF error")
    monkeypatch.setattr(S, "CACHE_DIR", str(tmp_path))
    S.store(reg.get()[0], dict(field="w"), Bad())
    assert os.listdir(tmp_path) == []
