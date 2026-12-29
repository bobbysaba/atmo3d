"""Cross-sections and 3D of a radar run through the map service (api/sections.py, api/maps.py):
from the native sweeps, with no regridding, as the sampler and the native scene give them."""
import json
import struct

import numpy as np
import pytest

import synthetic_radar as S
from atmo3d_radar import scene

BOX = (-18.0, 18.0, -18.0, 18.0)
LINE = (-15.0, -9.0, 16.0, 12.0)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient
    from atmo3d.api import create_app
    from atmo3d.registry import Registry
    folder = str(tmp_path_factory.mktemp("radar"))
    S.write(folder)
    with pytest.MonkeyPatch.context() as m:
        m.setattr("atmo3d.registry.remember", lambda path: None)
        with TestClient(create_app(folder, 0.5, 1)) as c:
            c.info = c.get("/api/run").json()
            c.native = Registry(folder, 0.5, 1).get()
            yield c


def ask(client, code=200, **params):
    r = client.get("/api/map", params=dict(dict(t=0), **params))
    assert r.status_code == code, r.text[:500]
    if code != 200:
        return r.json()["detail"]
    raw = r.content
    n, = struct.unpack_from("<I", raw)
    head = json.loads(raw[4:4 + n])
    arrays = {}
    for a in head["arrays"]:
        size = int(np.prod(a["shape"]))
        arrays[a["name"]] = np.frombuffer(raw, "<f4", size, 4 + n + 4 * a["offset"]).reshape(a["shape"])
    return head, arrays


def section(client, code=200, style=None, line=LINE, **params):
    if style:
        params["section_style"] = json.dumps(style)
    return ask(client, code, mode="section", line=",".join(map(str, line)),
               **dict(dict(section="reflectivity"), **params))


def surface(client, code=200, **params):
    return ask(client, code, mode="scene", fill="", contour="", **dict(dict(
        iso_field="reflectivity", iso=25, scene_box=",".join(map(str, BOX))), **params))


def test_the_page_is_told(client):
    assert client.info["scene_layers"] and "z" not in client.info
    assert not client.info["streamlines"] and not client.info["wind_frames"]


def test_section_is_the_sampler(client):
    run, F = client.native
    head, a = section(client)
    s, z = a["distance"], a["heights"]
    assert s[-1] == pytest.approx(np.hypot(31, 21)) and z[0] == 0
    assert z[-1] == pytest.approx(min(15, run.ztop))
    along = s.astype(float) / np.hypot(31, 21)
    want = run.sample(run.volume("reflectivity", 0), 0, LINE[0] + 31 * along[None], LINE[1] + 21 * along[None],
                      z.astype(float)[:, None])
    assert np.isfinite(want).any()
    # (positions went through float32: a point on the data's edge may fall either side)
    both = np.isfinite(want) & np.isfinite(a["section"])
    assert (np.isfinite(want) != np.isfinite(a["section"])).mean() < 0.01
    np.testing.assert_allclose(a["section"][both], want[both], atol=0.02)
    assert "between sweeps" in head["section"]["note"] and not head["section"]["terrain"]


def test_section_volumes_are_read_ahead(client):
    from fastapi.testclient import TestClient
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007),
                       headers={"sec-fetch-site": "same-origin"})
    r = local.post("/api/preload", params=dict(source=client.info["source"], t=0,
                                               fields="reflectivity", ahead=True))
    assert r.status_code == 200 and r.json() is True


def test_section_layers_mask_and_difference(client):
    plain = section(client, style=dict(top=1.0))[1]["section"]
    head, a = section(client, style=dict(
        top=1.0, fills=[dict(field="velocity")], contours=[dict(field="reflectivity", levels="20")],
        mask=dict(field="reflectivity", op=">=", value=20)))
    assert a["section:fill0"].shape == a["section"].shape and a["section:contour0:pos"].size
    assert np.nanmin(a["section"]) >= 20 > np.nanmin(plain)
    head, a = section(client, style=dict(minus=dict(t=0)))
    assert np.nanmax(np.abs(a["section"])) == 0 and head["section"]["difference"]


def test_section_refusals(client):
    far = client.info["extent"][1] + 5
    assert "inside" in section(client, 422, line=(0, 0, far, 0))
    assert "different points" in section(client, 422, line=(1, 1, 1, 1))
    assert "wind frame" in section(client, 422, style=dict(vectors=dict(vector="wind")))


def test_surface_is_the_native_one(client):
    run, F = client.native
    head, a = surface(client)
    want = scene.isosurface(run, 0, run.volume("reflectivity", 0), BOX, 25.0, 1, 0.0, 15.0)
    np.testing.assert_allclose(a["xyz"], np.column_stack([want[k] for k in "xyz"]), atol=1e-4)
    assert len(a["faces"]) == len(want["faces"])
    assert head["stride"] == 1 and "between sweeps" in head["note"]
    head, a = surface(client, iso=500)
    assert "xyz" not in a and head["step"] is None
    assert "xyz" in ask(client, mode="scene", fill="", contour="", iso_field="reflectivity", iso=25)[1]  # (the whole area)


def test_surface_mask(client):
    whole = surface(client)[1]["xyz"]
    mask = dict(field="ray_azimuth", op="<", value=180)
    part = surface(client, mask=json.dumps(mask))[1]["xyz"]
    assert whole[:, 0].min() < -5 and part[:, 0].min() > -4  # (the east half, and half a ray)


def test_floor_and_volume(client):
    head, a = surface(client, floor="reflectivity", fog="reflectivity", fog_low=0, fog_high=40, opacity=0.5)
    assert a["floorXYZ"].shape == (*head["floorShape"], 3) and (a["floorXYZ"][..., 2] == 0).all()
    alpha = a["floorRGBA"][..., 3]
    assert (alpha == 0).any() and (alpha == 255).any()  # (clear where there is no echo)
    assert head["shells"] and "shell0" in a and "indices0" in a


def test_scene_refusals(client):
    far = client.info["extent"][1] + 5
    assert "area" in surface(client, 422, scene_box=f"0,{far},0,10")
    assert "wind" in surface(client, 422, arrows="ground")
