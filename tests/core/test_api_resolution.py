"""Explore's 3D surface resolution, map vectors and sounding base state (atmo3d.api)."""
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from atmo3d.api import create_app
from atmo3d.core import vectors, volume3d
from atmo3d.core.fields import Fields
from atmo3d.registry import Registry
from api_demo import DEMO, unpack


@pytest.fixture(scope="module")
def demo():
    with TestClient(create_app(DEMO, 1, 1)) as client:
        run, F = Registry(DEMO, 1.0, 1).get()
        yield client, run, F


def scene(client, **params):
    r = client.get("/api/map", params=dict(dict(t=6, mode="scene", iso=5, sigma=0), **params))
    assert r.status_code == 200, r.text
    return unpack(r.content)


def test_scene_stride(demo, monkeypatch):
    client, run, F = demo
    w, box = F.role("w"), (run.xh[0], run.xh[-1], run.yh[0], run.yh[-1])
    assert scene(client)[0]["stride"] == 1  # (the demo is small)
    head, arrays = scene(client, res=2)
    mesh = volume3d.isosurface(run, F.volume(w, 6), box, 5, 2, 0, 15)
    assert head["stride"] == 2
    np.testing.assert_array_equal(arrays["xyz"], np.column_stack([mesh[k] for k in "xyz"]))
    monkeypatch.setattr(volume3d, "auto_stride", lambda *a: 3)
    assert scene(client)[0]["stride"] == 3 and scene(client, res=1)[0]["stride"] == 1
    assert client.get("/api/map?t=6&mode=scene&res=9").status_code == 422


@pytest.mark.parametrize("masked", [False, True])
def test_scene_reads_only_the_box_when_a_field_does_not_fit(demo, monkeypatch, masked):
    client, run, F = demo
    box = run.xh[3], run.xh[-4], run.yh[5], run.yh[-3]
    params = dict(res=2, scene_box=",".join(map(str, box)))
    if masked:
        params["mask"] = json.dumps(dict(field=F.role("refl"), k=0, op=">=", value=20))
    _, want = scene(client, **params)
    monkeypatch.setattr(Fields, "fits", lambda *a: False)
    monkeypatch.setattr(Fields, "volume", lambda *a, **k: pytest.fail("read a whole volume"))
    _, got = scene(client, **params)
    assert len(want["faces"])
    np.testing.assert_array_equal(got["faces"], want["faces"])
    np.testing.assert_allclose(got["xyz"], want["xyz"], atol=1e-4)


def test_map_vectors(demo):
    client, run, F = demo
    keys = [v["key"] for v in client.get("/api/run").json()["vectors"]]
    assert keys == list(vectors.options(F).values())
    if "hvort" not in keys:
        pytest.skip("the demo has no horizontal vorticity")
    _, arrays = unpack(client.get("/api/map?t=6&wind=ground&wk=3&vector=hvort").content)
    for key, want in zip("uv", vectors.plane(F, "hvort", 6, "level", 3)):
        np.testing.assert_allclose(arrays[key], want, rtol=1e-3, atol=1e-5)
    assert client.get("/api/map?t=6&wind=ground&wk=3&vector=nope").status_code == 422


def test_several_map_vectors(demo):
    """Further vectors keep their place in the list, with a gap for one left out."""
    client, run, F = demo
    more = [None, dict(frame="ground", k=5)]
    _, arrays = unpack(client.get("/api/map", params=dict(t=6, wind="grid", wk=3, winds=json.dumps(more))).content)
    assert "wind1:u" not in arrays
    for prefix, k, frame in (("", 3, "grid"), ("wind2:", 5, "ground")):
        for key, want in zip("uv", vectors.plane(F, "wind", 6, "level", k, frame)):
            np.testing.assert_allclose(arrays[prefix + key], want, rtol=1e-3, atol=1e-5)
    for bad in ([dict(frame="ground", k=-1)], [dict(frame="storm", k=0)], [more[1]] * 4,
                [dict(frame="ground", k=0, vector="nope")]):
        assert client.get("/api/map", params=dict(t=6, wind="grid", winds=json.dumps(bad))).status_code == 422


def test_sounding_base_state(demo):
    client, run, _ = demo
    info = client.get("/api/run").json()
    body = dict(source=info["source"], points=[dict(t=6, x=float(run.xh[5]), y=float(run.yh[5]))])
    plain = client.post("/api/soundings", json=body).json()
    r = client.post("/api/soundings", json=dict(body, base=True))
    if not info["base_state"]:
        assert r.status_code == 422 and "base state" in r.json()["detail"]
        return
    assert r.status_code == 200, r.text[:300]
    got = r.json()
    assert got["image"] != plain["image"] and got["sizes"] == plain["sizes"]
    for a, b in zip(plain["rows"], got["rows"]):  # (one more column; the sounding's own unchanged)
        assert len(b) == len(a) + (len(a) > 2) and b[:2] == a[:2]
