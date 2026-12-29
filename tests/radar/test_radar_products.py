"""Azimuthal shear, column products, VAD winds, storms placed by hand and the storm-relative
velocity (atmo3d_radar.products), against fields whose answers are known."""
import json

import numpy as np
import pytest

import synthetic_radar as S
from atmo3d_radar import beam, products
from test_radar_views import ask, client, section  # noqa: F401  (client: the fixture)

RANGES = 2.0 + 0.25 * np.arange(200)


class Sweeps:
    def __init__(self, elev, nray=360):
        self.elev = np.asarray(elev, float)
        self.az = np.tile((np.arange(nray) + 0.5) * 360 / nray, (len(elev), 1))

    def __len__(self):
        return len(self.elev)


def xy(az, elev):
    s = RANGES * np.cos(np.radians(elev))
    a = np.radians(az)[:, None]
    return s * np.sin(a), s * np.cos(a), a


# ---- azimuthal shear
@pytest.mark.parametrize("spin", [0.01, -0.01])  # 1/s: half the vorticity 0.02
def test_shear_of_solid_rotation(spin):
    sw = Sweeps([0.5])
    x, y, a = xy(sw.az[0], 0.5)
    u, v = -spin * 1000 * (y - 20), spin * 1000 * (x - 5)  # (about 5 km east, 20 km north)
    got = products.azimuthal_shear(u * np.sin(a) + v * np.cos(a), sw.az[0], RANGES, 0.5)
    near = np.hypot(x - 5, y - 20) < 3
    assert np.isfinite(got[near]).all()
    # (1/r) dVr/da exactly: the spin at the vortex's centre, more nearer the radar, less beyond
    want = spin * (20 * np.cos(a) + 5 * np.sin(a)) / np.hypot(x, y)
    np.testing.assert_allclose(got[near], want[near], rtol=0.02)


def test_shear_across_north_and_gaps():
    sw = Sweeps([0.5])
    _, _, a = xy(sw.az[0], 0.5)
    v = 10 * np.sin(a) * np.ones(len(RANGES))
    whole = products.azimuthal_shear(v, sw.az[0], RANGES, 0.5)
    assert np.isfinite(whole[:, 1:-1]).all()  # (first and last rays: neighbours; end gates: under 3 gates)
    padded = np.vstack([v[:200], np.full((160, 200), np.nan)])
    az = np.where(np.arange(360) < 200, sw.az[0], np.nan)
    part = products.azimuthal_shear(padded, az, RANGES, 0.5)
    assert np.isnan(part[200:]).all()
    np.testing.assert_allclose(part[80:120], whole[80:120], rtol=1e-5)
    # one echo gate alone is no shear
    lone = np.full_like(v, np.nan)
    lone[50, 50] = 30
    assert np.isnan(products.azimuthal_shear(lone, sw.az[0], RANGES, 0.5)).all()


# ---- KDP
def test_kdp_is_half_the_phase_slope():
    phase = (300 + 2 * 1.5 * (RANGES - 2)) % 360 * np.ones((8, 1))  # 1.5 deg/km, folding once
    rho, dbz = np.full_like(phase, 0.99), np.where(RANGES < 25, 50.0, 30.0) * np.ones((8, 1))
    rho[:, 100:103] = 0.88  # (in the fits, not given a value)
    rho[:, 150:] = 0.5      # (not weather)
    got = products.specific_phase(phase, rho, dbz, RANGES)
    np.testing.assert_allclose(got[:, :100], 1.5, atol=1e-4)
    assert np.isnan(got[:, 100:103]).all() and np.isnan(got[:, 150:]).all()
    # heavy echo takes the 9 gates about it, light echo 25
    step = np.where(np.arange(200) >= 60, 20.0, 0.0) * np.ones((8, 1))
    for z, half in ((50.0, 4), (30.0, 12)):
        k = products.specific_phase(step, np.full_like(step, 0.99), np.full_like(step, z), RANGES)[0]
        hit = np.flatnonzero(np.abs(k) > 1e-6)
        assert (hit[0], hit[-1]) == (60 - half, 59 + half)


# ---- echo top and VIL
def test_echo_top_interpolates_in_elevation():
    sw = Sweeps([1.0, 3.0, 5.0], 36)
    vol = np.empty((3, 36, 200))
    vol[:] = np.array([40.0, 28.5, 8.5])[:, None, None]  # 18.5 dBZ halfway: at 4 degrees
    top, vil, density = products.columns(vol, sw, RANGES)
    _, s = beam.gate_position(RANGES, 1.0)
    inside = slice(5, 190)  # (the 5 degree sweep ends a little nearer)
    np.testing.assert_allclose(top[:, inside], np.tile(products.height_at(s, 4.0)[inside], (36, 1)), rtol=1e-5)
    np.testing.assert_allclose(density, vil / top, rtol=1e-5)
    h, sg = beam.gate_position(RANGES, 4.0)
    np.testing.assert_allclose(products.height_at(sg, 4.0), h, atol=1e-6)


def test_echo_top_at_the_highest_sweep_is_the_beams_top():
    sw = Sweeps([1.0, 3.0], 36)
    top, _, _ = products.columns(np.full((2, 36, 200), 40.0), sw, RANGES)
    _, s = beam.gate_position(RANGES, 1.0)
    np.testing.assert_allclose(top[0, 5:190], products.height_at(s, 3.0 + beam.BEAMWIDTH / 2)[5:190], rtol=1e-5)
    none, vil, _ = products.columns(np.full((2, 36, 200), 10.0), sw, RANGES)
    assert np.isnan(none).all() and (vil > 0).all()
    assert all(np.isnan(x).all() for x in products.columns(np.full((2, 36, 200), np.nan), sw, RANGES))


def test_vil_of_uniform_echo():
    sw = Sweeps([1.0, 3.0, 3.02, 5.0], 36)  # (a repeated elevation counts once)
    _, vil, _ = products.columns(np.full((4, 36, 200), 40.0), sw, RANGES)
    _, s = beam.gate_position(RANGES, 1.0)
    want = 3.44e-6 * (10 ** 4.0) ** (4 / 7) * 1000 * products.height_at(s, 5.0)
    np.testing.assert_allclose(vil[0, 5:190], want[5:190], rtol=1e-4)
    hail, cap = (products.columns(np.full((4, 36, 200), z), sw, RANGES)[1] for z in (70.0, 56.0))
    np.testing.assert_allclose(hail, cap)  # (56 dBZ at most)
    assert np.nanmax(hail) <= 80


# ---- VAD
def test_vad_recovers_the_wind():
    az, rng = np.arange(360) + 0.5, np.random.default_rng(1)
    a, cos = np.radians(az), np.cos(np.radians(5.0))
    v = (12 * np.sin(a) - 7 * np.cos(a)) * cos + rng.normal(0, 0.5, 360)
    v[40:60] = 0.0  # (ground clutter)
    got = products.fit_wind(v, az, 5.0)
    assert got["ok"] and got["u"] == pytest.approx(12, abs=0.3) and got["v"] == pytest.approx(-7, abs=0.3)
    assert products.fit_wind(np.where(az < 20, v, np.nan), az, 5.0) is None
    assert not products.fit_wind(v + 9.0, az, 5.0)["ok"]                  # (not symmetric)
    assert not products.fit_wind(v + rng.normal(0, 9, 360), az, 5.0)["ok"]  # (too scattered)


# ---- in the app
def tracked(client):
    """A client that may edit tracks, and two fixes placed by hand 3 km apart."""
    from fastapi.testclient import TestClient
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    fixes = {}
    for t, x in ((0, 1.0), (1, 4.0)):
        r = local.post("/api/track", json=dict(source=client.info["source"], action="place", start=0, end=1,
                                               t=t, fixes=fixes, point=dict(x=x, y=2.0, source="manual")))
        assert r.status_code == 200, r.text
        fixes = r.json()
    return local, fixes


def test_storms_are_placed_by_hand(client):
    assert client.info["capabilities"]["tracking"] and client.info["track_metrics"] == {}
    assert not client.info["storm_winds"]
    local, fixes = tracked(client)
    dt = np.diff(client.info["times"])[0]
    assert fixes["0"]["motion"] == pytest.approx([3000 / dt, 0], abs=0.01)
    r = local.post("/api/track", json=dict(source=client.info["source"], action="track", start=0, end=1, t=0,
                                           fixes=fixes))
    assert r.status_code == 422


def test_storm_relative_velocity_needs_a_motion(client):
    from atmo3d.api.user_fields import field_list
    run, F = client.native
    name = "velocity_storm_relative"
    assert next(f for f in client.info["fields"] if f["name"] == name)["tracked"]
    assert name not in [f["name"] for f in field_list(F)[0]]  # (Figures' list)
    got = F.plane(name, 0, "sweep", 0, storm=(8.0, -3.0))
    az, e = np.radians(run.sweeps(0).az[0])[:, None], np.radians(run.sweeps(0).elev[0])
    want = F.plane("velocity_dealiased", 0, "sweep", 0) - (8 * np.sin(az) - 3 * np.cos(az)) * np.cos(e)
    np.testing.assert_allclose(got, want, atol=1e-4)
    # the map and a section: refused without a motion, and moved by it with one
    still, moving = dict(storm_u=0, storm_v=0), dict(storm_u=8, storm_v=-3)
    r = client.get("/api/map", params=dict(t=0, fill=name, contour=""))
    assert r.status_code != 200 and "needs a storm motion" in r.text
    _, a = ask(client, fill=name, contour="", **still)
    _, b = ask(client, fill=name, contour="", **moving)
    assert np.nanmax(np.abs(a["fill:values"] - b["fill:values"])) > 5
    _, a = section(client, section=name, **still)
    _, b = section(client, section=name, **moving)
    assert np.nanmax(np.abs(a["section"] - b["section"])) > 2


def test_products_are_mapped(client):
    run, F = client.native
    dims = {f["name"]: f["ndim"] for f in client.info["fields"]}
    assert dims["azimuthal_shear"] == 3 and all(dims[n] == 2 for n in products_2d())
    for n in products_2d():
        head, a = ask(client, fill=n, contour="")
        assert np.isfinite(a["fill:values"]).any(), n
        assert np.nanmax(a["fill:values"]) <= np.nanmax(F.plane(n, 0)) * 1.001


def products_2d():
    from atmo3d_radar.run import COLUMNS
    return list(COLUMNS)


def test_vad_tool(client):
    r = client.post("/api/tool", json=dict(key="vad", source=client.info["source"], t=0, field="reflectivity"))
    assert r.status_code == 200, r.text
    assert "velocity azimuth display" in json.dumps(r.json())
