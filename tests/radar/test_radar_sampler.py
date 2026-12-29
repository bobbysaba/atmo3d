"""The radar sampler and the views built on it: values at any x, y, z
(atmo3d_radar.sampler), constant-height and column-max maps, cross-sections, the column
under a click, and 3D isosurfaces in index space (atmo3d_radar.scene), on the synthetic
volumes of tests/synthetic_radar.py, whose reflectivity is linear in azimuth, gate and
elevation: the sampler, linear in each, must give it back exactly between the gates."""
import numpy as np
import pytest

import synthetic_radar as S
from atmo3d.core import render, volume3d

from atmo3d_radar import beam, ppi, readout, sampler, scene  # noqa: E402


@pytest.fixture(scope="module")
def rreg(tmp_path_factory):
    from atmo3d.registry import Registry
    d = tmp_path_factory.mktemp("radar")
    S.write(str(d))
    return Registry(str(d), 0.5, 1)


@pytest.fixture(scope="module")
def rf(rreg):
    return rreg.get()  # (PolarRun, Fields)


def _points(run, t, n, seed=0, margin=0.02):
    """n random points inside the sweeps of time t (azimuth, elevation, range), away from
    north (where ray azimuths wrap) and from the missing gates (multiples of 7) and
    their neighbours: x, y, z and their (az, el, g)."""
    sw = run.sweeps(t)
    rng = np.random.default_rng(seed)
    az = rng.uniform(5.0, 350.0, 4 * n)
    el = rng.uniform(sw.elev[0] + margin, sw.elev[-1] - margin, 4 * n)
    g = rng.uniform(1.0, S.NG - 2.0, 4 * n)
    ok = (np.floor(g) % 7 != 0) & (np.ceil(g) % 7 != 0)
    az, el, g = az[ok][:n], el[ok][:n], g[ok][:n]
    h, s = beam.gate_position(S.R0 + g * S.DR, el)
    x, y = s * np.sin(np.radians(az)), s * np.cos(np.radians(az))
    return x, y, h, (az, el, g)


# ------------------------------------------------------------------ the sampler
def test_sampler_gives_back_a_linear_field(rf):
    run, _ = rf
    x, y, z, (az, el, g) = _points(run, 0, 3000)
    got = sampler.sample(run, run.volume("reflectivity", 0), 0, x, y, z)
    assert np.allclose(got, S.refl(az, g, el), atol=2e-3)


def test_sampler_heights(rf):
    run, _ = rf
    x, y, z, _ = _points(run, 0, 2000, seed=1)
    got = sampler.sample(run, run.volume("beam_height", 0), 0, x, y, z)
    assert np.nanmax(np.abs(got - z)) < 1e-3  # (km: under a metre)


def test_sampler_beyond_the_sweeps(rf):
    run, _ = rf
    sw = run.sweeps(0)
    vol = run.volume("velocity", 0)
    r = 10.0
    half = beam.BEAMWIDTH / 2
    for e, want in ((sw.elev[-1] + 0.8 * half, True), (sw.elev[-1] + 1.5 * half, False),
                    (sw.elev[0] - 0.8 * half, True), (sw.elev[0] - 1.5 * half, False)):
        h, s = beam.gate_position(r, e)
        v = sampler.sample(run, vol, 0, s * np.sin(1.0), s * np.cos(1.0), h)
        assert np.isfinite(v) == want, e


def test_sampler_nearest_and_max_gap(rf):
    run, _ = rf
    vol = run.volume("reflectivity", 0)
    sw = run.sweeps(0)
    # nearest: on sweep 1's beam, near gate 12 and ray 40.5 deg, the gate's value
    h, s = beam.gate_position(S.R0 + 12.2 * S.DR, sw.elev[1])
    a = np.radians(41.0)
    v = sampler.sample(run, vol, 0, s * np.sin(a), s * np.cos(a), h, method="nearest")
    assert np.isclose(v, S.refl(40.5, 12, sw.elev[1]), atol=1e-4)
    # max gap: midway between two sweeps, NaN once the gap there is over it
    e = 0.5 * (sw.elev[0] + sw.elev[1])
    h, s = beam.gate_position(15.0, e)
    gap = 15.0 * np.radians(sw.elev[1] - sw.elev[0])
    assert np.isfinite(sampler.sample(run, vol, 0, s * np.sin(a), s * np.cos(a), h))
    assert np.isfinite(sampler.sample(run, vol, 0, s * np.sin(a), s * np.cos(a), h,
                                      max_gap_km=1.1 * gap))
    assert np.isnan(sampler.sample(run, vol, 0, s * np.sin(a), s * np.cos(a), h,
                                   max_gap_km=0.9 * gap))


def test_sampler_settings(rf, monkeypatch):
    from atmo3d import config
    run, _ = rf
    assert run.sampling() == ("linear", 0.0)
    monkeypatch.setitem(config._state["cli"], "radar_max_gap_km", (0.5, "test"))
    monkeypatch.setitem(config._state["cli"], "radar_sampling", ("nearest", "test"))
    assert run.sampling() == ("nearest", 0.5)
    assert "nearest" in run.view_note() and "0.5 km" in run.view_note()


# ------------------------------------------------------------------ maps
def _map(run, F, level):
    """The map of reflectivity at the first time and a level: (values, the window drawn)."""
    from atmo3d.api.maps import compute_map
    arrays = compute_map(run, F, 0, "reflectivity", level, "", 0, maxpix=120)[1]
    return dict(arrays)["fill:values"], run.map_window(run.extent, 120)


def test_constant_height_map(rf):
    run, F = rf
    vals, win = _map(run, F, "0.3km")
    x, y = ppi.pixels(win)
    X, Y = np.meshgrid(x, y)
    want = sampler.sample(run, run.volume("reflectivity", 0), 0, X, Y, 0.3)
    assert np.isfinite(want).any()
    assert np.allclose(vals, want, atol=1e-3, equal_nan=True)


def test_column_max_map(rf):
    run, F = rf
    vals, win = _map(run, F, "max")
    vol = run.volume("reflectivity", 0)
    stack = np.stack([ppi.raster(run, vol[k], 0, k, win)[2] for k in range(3)])
    want = np.where(np.isfinite(stack).any(axis=0),
                    np.nanmax(np.where(np.isfinite(stack), stack, -np.inf), axis=0), np.nan)
    assert np.allclose(vals, want, atol=1e-3, equal_nan=True)


def test_map_title_levels(rf):
    run, _ = rf
    assert run.level_text(0, "height", 2.0) == " @ 2 km"
    assert "column max" in run.level_text(0, "colmax", 0)
    assert run.level_text(0, "sweep", 0) == f" @ {run.sweeps(0).label(0)} sweep"


# ------------------------------------------------------------------ sections
def test_section_is_the_sampler_along_the_line(rf):
    run, F = rf
    A, B = (-15.0, -5.0), (15.0, 8.0)
    s, x, y, (ex, ey) = render.section_coords(run, A, B)
    assert np.isclose(s[-1], np.hypot(30.0, 13.0)) and np.allclose(x[[0, -1]], [-15, 15])
    assert np.isclose(np.hypot(ex, ey), 1.0)
    zq = np.linspace(0.0, 0.8, 40)
    got = render.section_field(F, "reflectivity", 0, x, y, zq)
    want = sampler.sample(run, run.volume("reflectivity", 0), 0, x[None], y[None],
                          zq[:, None])
    assert got.shape == (zq.size, s.size)
    assert np.array_equal(got, want, equal_nan=True) and np.isfinite(got).any()


# ------------------------------------------------------------------ the column
def test_column_under_a_click(rf):
    run, F = rf
    line, pts = readout.column(run, F, 0, 5.0, 8.0, "reflectivity")
    want = sampler.sample(run, run.volume("reflectivity", 0), 0, np.full(line["z"].shape, 5.0),
                          np.full(line["z"].shape, 8.0), line["z"])
    assert np.array_equal(line["v"], want, equal_nan=True)
    sw = run.sweeps(0)
    assert len(pts["z"]) == 3 and pts["sweep"] == [sw.label(k) for k in range(3)]
    g = ppi.gate_at(run, 0, 2, 5.0, 8.0)
    assert np.isclose(pts["z"][2], g["height"])
    assert np.isclose(pts["v"][2], S.refl(g["az"], g["gate"], sw.elev[2]), atol=0.01)


# ------------------------------------------------------------------ 3D
def test_isosurface_vertices_lie_on_the_value(rf):
    run, _ = rf
    vol = run.volume("reflectivity", 0)
    box = (-18.0, 18.0, -18.0, 18.0)
    m = scene.isosurface(run, 0, vol, box, 25.0, 1, 0.0, 15.0)
    assert m is not None and len(m["faces"]) > 50
    x, y, z = m["x"], m["y"], m["z"]
    assert (x >= box[0]).all() and (x <= box[1]).all() and (z <= 15.0).all()
    assert m["faces"].max() < len(x)
    # (the surface is linear in sweep, azimuth and gate, as the sampler is): away from
    # north and from the missing gates (which the surface wraps: missing counts as
    # below), the volume at a vertex is the value
    az, _, r = beam.polar_of(x, y, z)
    g = (r - S.R0) / S.DR
    hole = np.abs(g - 7 * np.round(g / 7)) < 1.05
    v = sampler.sample(run, vol, 0, x, y, z)
    ok = (az > 12) & (az < 348) & np.isfinite(v) & ~hole
    assert ok.sum() > 20 and np.allclose(v[ok], 25.0, atol=0.05)


def test_isosurface_in_a_sector(rf):
    run, _ = rf
    vol = run.volume("reflectivity", 0)
    box = (5.0, 18.0, 5.0, 18.0)  # (north-east: not around the radar)
    full, a0, width = scene._sector(box)
    assert not full and 15 < a0 < 20 and 50 < width < 60
    m = scene.isosurface(run, 0, vol, box, 25.0, 1, 0.0, 15.0)
    assert m is not None
    assert (m["x"] >= 5.0).all() and (m["y"] >= 5.0).all()


def test_build_scene_on_radar(rf):
    run, F = rf
    spec = dict(t=0, box=(-18.0, 18.0, -18.0, 18.0), ztop=15.0, exag=2.0, smooth=0.0,
                res=0, isos=[dict(var="reflectivity", val=25.0, color="#f00", op=1.0),
                             dict(var="velocity", val=500.0, color="#0f0", op=1.0)],
                storm=None, fstorm=(None, ""), vecs=[],
                stream=dict(on=False),
                ground=dict(on=True, var="reflectivity", z=0.2, cmap="Field default",
                            rev=False, range="data", lo=0.0, hi=0.0))
    sc = volume3d.build_scene(run, F, spec)
    assert len(sc["meshes"]) == 1 and sc["stream"] is None and sc["vecs"] == []
    assert any("Doppler velocity = 500" in n or "= 500" in n for n in sc["notes"])
    g = sc["ground"]
    assert g["a"].shape == (len(g["y"]), len(g["x"])) and np.isfinite(g["a"]).any()
    assert "above the radar" in g["title"]


def test_volume_on_radar_is_the_sampler_on_a_regular_grid(rf):
    run, F = rf
    box = (-18.0, 18.0, -18.0, 18.0)
    spec = dict(t=0, box=box, ztop=6.0, exag=2.0, smooth=0.0, res=0, isos=[],
                storm=None, fstorm=(None, ""), vecs=[], stream=dict(on=False),
                ground=dict(on=False, var=None),
                vol=dict(volume3d.VOLUME, on=True, var="reflectivity"))
    sc = volume3d.build_scene(run, F, spec)
    q = sc["volume"]
    assert sc["meshes"] == [] and q is not None
    assert q["a"].shape == (len(q["z"]), len(q["y"]), len(q["x"]))
    assert q["z"][0] == 0.0 and q["z"][-1] == 6.0 and q["x"][0] == -18.0
    assert (q["lo"], q["hi"]) == (0.0, 75.0) and "above the radar" in q["title"]
    # (the synthetic sweeps reach about 1 km up: the volume is empty above)
    vol = run.volume("reflectivity", 0)
    for k, j, i in np.argwhere(np.isfinite(q["a"]))[::997][:5]:
        want = run.sample(vol, 0, q["x"][i], q["y"][j], q["z"][k])
        assert np.allclose(q["a"][k, j, i], want)
    assert np.isfinite(q["a"][1]).mean() > 0.5 and np.isnan(q["a"][-1]).all()


def test_floor_at_0_is_the_lowest_sweep_on_the_ground(rf):
    from atmo3d_radar import ppi
    run, F = rf
    box = (-18.0, 18.0, -18.0, 18.0)
    fs = dict(on=True, var="reflectivity", z=0.0, cmap="Field default", rev=False,
              range="data", lo=0.0, hi=0.0)
    g = scene.floor(run, F, fs, box, 0, (None, ""))
    assert g["title"].endswith("0.5° sweep (on the ground)") and (g["lo"], g["hi"]) == (0, 75)
    _, _, want = ppi.raster(run, run.read_sweep("reflectivity", 0, 0), 0, 0,
                            ppi.window(run, box, 300))
    assert np.allclose(g["a"], want, equal_nan=True) and np.isfinite(g["a"]).mean() > 0.3
    above = scene.floor(run, F, dict(fs, z=0.2), box, 0, (None, ""))
    assert "200 m above the radar" in above["title"]
