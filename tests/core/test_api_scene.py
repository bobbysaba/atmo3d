"""3D scenes from /api/map: surfaces, floors, streamlines, volumes."""
import json
import os

import numpy as np
import pytest

from api_demo import DEMO, client, unpack  # noqa: F401

pytest.importorskip("fastapi")


def test_scene_reuses_only_matching_mesh(client, monkeypatch):
    from atmo3d.core import volume3d

    calls = []
    build = volume3d.isosurface

    def count(*args, **kwargs):
        calls.append(args[3])
        return build(*args, **kwargs)

    monkeypatch.setattr(volume3d, "isosurface", count)
    for t, iso in [(6, 10), (7, 10), (6, 10), (6, 5)]:
        response = client.get("/api/map", params=dict(t=t, mode="scene", iso=iso))
        assert response.status_code == 200
    assert calls == [10, 10, 5]


def test_scene_floor(client):
    run = client.get("/api/run").json()
    params = dict(t=6, mode="scene")
    for field in (run["refl"], "cref"):
        head, arrays = unpack(client.get("/api/map", params=dict(params, floor=field)).content)
        rows, cols = head["floorShape"]
        assert arrays["floorRGBA"].shape == (rows, cols, 4)
        xyz = arrays["floorXYZ"]
        assert xyz.shape == (rows, cols, 3)
        assert np.all(np.diff(xyz[0, :, 0]) > 0)
        assert np.all(np.diff(xyz[:, 0, 1]) > 0)
    assert client.get("/api/map", params=dict(params, floor="missing")).status_code == 422


def test_scene_floor_says_when_it_is_thinned(client, monkeypatch):
    """A floor of more points than the page's limit keeps every nth, and says so."""
    from atmo3d.api import maps
    ask = lambda: unpack(client.get("/api/map", params=dict(t=5, mode="scene", floor="cref")).content)[0]
    monkeypatch.setattr(maps, "FLOOR_MOST", 20)
    head = ask()
    assert head["floorStride"] > 1 and max(head["floorShape"]) <= 20


def test_scene_area(client):
    run = client.get("/api/run").json()
    x, y = run["xh"], run["yh"]
    box = (x[5], x[-6], y[7], y[-8])
    params = dict(t=6, mode="scene", scene_box=",".join(map(str, box)))
    from atmo3d.core.volume3d import isosurface
    from atmo3d.registry import Registry

    reader, fields = Registry(DEMO, 1.0, 1).get()
    for t in (6, 7):
        reply = client.get("/api/map", params=dict(params, t=t))
        assert reply.status_code == 200, reply.text
        _, arrays = unpack(reply.content)
        mesh = isosurface(reader, fields.volume(fields.role("w"), t), box, 10, 1, 0, 15)
        if mesh is None:
            assert "xyz" not in arrays
        else:
            np.testing.assert_array_equal(arrays["xyz"], np.column_stack([mesh[k] for k in "xyz"]))
    for invalid in ("1,2", "0,0,0,0", "nan,1,2,3", "-1e8,0,0,1"):
        response = client.get("/api/map", params=dict(params, scene_box=invalid))
        assert response.status_code == 422 and "3D area" in response.json()["detail"]


@pytest.mark.parametrize("params,iso,sigma", [("", 10, 0), ("&iso=5&sigma=0.5", 5, .5)])
def test_scene_matches_v2_at_two_times(client, params, iso, sigma):
    from atmo3d.core.volume3d import isosurface
    from atmo3d.registry import Registry

    run, fields = Registry(DEMO, 1.0, 1).get()
    box = (run.xh[0], run.xh[-1], run.yh[0], run.yh[-1])
    found = False
    for t in (6, 7):
        head, arrays = unpack(client.get(f"/api/map?t={t}&mode=scene{params}").content)
        assert head["time"] == run.times[t]
        mesh = isosurface(run, fields.volume(fields.role("w"), t), box, iso, 1, sigma, 15)
        if mesh is None:
            assert "xyz" not in arrays and "faces" not in arrays
            continue
        found = True
        assert head["step"] == mesh["step"]
        np.testing.assert_array_equal(arrays["faces"], mesh["faces"])
        np.testing.assert_array_equal(arrays["xyz"], np.column_stack([mesh[k] for k in "xyz"]))
    assert found


def test_scene_streamlines(client):
    assert client.get("/api/run").json()["streamlines"]
    settings = dict(frame="ground", n=4, z=1, box=[-5, 5, -4, 4])
    response = client.get("/api/map", params=dict(t=6, mode="scene", stream=json.dumps(settings)))
    assert response.status_code == 200, response.text
    head, arrays = unpack(response.content)
    assert 0 < head["stream_count"] <= 16
    assert arrays["flow"].shape[1:] == (2, 3) and np.isfinite(arrays["flow"]).all()
    seeds = arrays["seeds"]
    assert seeds.shape == (head["stream_count"], 3)
    assert (abs(seeds[:, 0]) <= 5).all() and (abs(seeds[:, 1]) <= 4).all()
    for change in (dict(frame="storm"), dict(n=0), dict(box=[1, -1, 0, 1])):
        params = dict(t=6, mode="scene", stream=json.dumps(dict(settings, **change)))
        assert client.get("/api/map", params=params).status_code == 422


def test_volume_and_lowest_level_arrows(client):
    params = dict(t=7, mode="scene", fog="dbz", opacity=.6, arrows="ground")
    result = client.get("/api/map", params=params)
    assert result.status_code == 200, result.text
    head, arrays = unpack(result.content)
    assert head["shells"]
    for i, shell in enumerate(head["shells"]):
        assert 0 < shell["opacity"] <= .6
        xyz, faces = arrays[f"shell{i}"], arrays[f"indices{i}"]
        assert xyz.shape[1] == faces.shape[1] == 3
        assert 0 <= faces.min() <= faces.max() < len(xyz)
    assert arrays["arrows"].shape[1:] == (2, 3)
    assert np.isfinite(arrays["arrows"]).all()
    # Each arrow starts with a shaft, followed by two head segments.
    _, scaled = unpack(client.get("/api/map", params=dict(params, arrow_ref=10)).content)
    def longest(data):
        shafts = data["arrows"][::3, :, :2]
        return np.linalg.norm(shafts[:, 1] - shafts[:, 0], axis=1).max()
    np.testing.assert_allclose(longest(scaled), 2 * longest(arrays), rtol=1e-4)
    for change in (dict(fog="cref"), dict(opacity=-1), dict(arrows="storm"), dict(arrow_ref=0)):
        assert client.get("/api/map", params=dict(params, **change)).status_code == 422


def test_streamline_samples_match_the_field(client):
    from fastapi.testclient import TestClient

    from atmo3d.core import volume3d
    from atmo3d.registry import Registry

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    info = local.get("/api/run").json()
    stream = dict(frame="ground", n=4, z=1, box=[-5, 5, -4, 4])
    t = 6
    head, arrays = unpack(local.get("/api/map", params=dict(t=t, mode="scene", stream=json.dumps(stream))).content)
    assert sum(head["stream_edges"]) == len(arrays["flow"])
    assert head["stream_vorticity"]
    run, fields = Registry(DEMO, 1.0, 1).get()
    wind = fields.cat.names(("u", "v", "w"))
    offset = volume3d.frame_offset(run, "ground", None)
    # Same fixed seed grid as the map's. Read the first complete trace directly.
    st = volume3d.streamlines(run, *(fields.volume(n, t) for n in wind), info["extent"], 15, 1, 4,
                              direction="both", offset=offset, seed_box=stream["box"])
    a, b, sd = st["segs"][0]
    x, y, z = (np.asarray(st[k][a:b], np.float64) for k in "xyz")
    points = np.column_stack((x, y, z))
    np.testing.assert_array_equal(arrays["seeds"][0], points[sd-a])
    distance = np.r_[0., np.cumsum(np.sqrt(np.diff(x)**2 + np.diff(y)**2 + np.diff(z)**2))]
    distance -= distance[sd-a]

    def sample(volume):
        return volume3d.sample_points(run, volume, x, y, z, t)

    u, v, w = (sample(run.volume(n, t)) for n in wind)
    u, v = u - offset[0], v - offset[1]
    speed = np.sqrt(u*u + v*v + w*w)
    ox, oy, oz = (sample(run.volume(n, t)) for n in fields.cat.names(("xvort", "yvort", "zvort")))
    ws = (ox*u + oy*v + oz*w) / np.maximum(speed, 1e-6)
    query = dict(source=info["source"], t=t, stream=stream, seeds=[points[sd-a].tolist(), [999, 999, 1]])
    for field, expected in [("_speed", speed), ("_ws", ws), ("dbz", fields.at_points("dbz", t, sample))]:
        response = local.post("/api/streamline", json=dict(query, field=field))
        assert response.status_code == 200, response.text
        line, absent = response.json()
        assert absent is None and line["index"] == 0
        np.testing.assert_allclose(line["points"], points, atol=1e-6)
        np.testing.assert_allclose(line["distance"], distance, atol=1e-6)
        np.testing.assert_allclose(np.asarray(line["values"], float), expected, rtol=1e-5, atol=1e-6)
    assert local.post("/api/streamline", json=dict(query, source="old")).status_code == 409
    for bad in (dict(field="unknown"), dict(stream=dict(stream, frame="storm")),
                dict(scene_box=[1, -1, 0, 1]), dict(seeds=query["seeds"] * 3)):
        assert local.post("/api/streamline", json=dict(query, **bad)).status_code == 422


def test_scene_without_map_layers(client):
    info = client.get("/api/run").json()
    for t in (6, 7):
        params = dict(t=t, mode="scene", fill="", contour="", maxpix=1, iso_field=info["contour"])
        response = client.get("/api/map", params=params)
        assert response.status_code == 200, response.text
        scene, arrays = unpack(response.content)
        assert scene["layers"] == [] and "window" not in scene and "step" in scene
        assert "fill:values" not in arrays and "contour:values" not in arrays
        linked, planes = unpack(client.get("/api/map", params=dict(t=t, mode="linked")).content)
        assert scene["time"] == linked["time"] == info["times"][t]
        assert planes["fill:values"].size > 1 and planes["contour:values"].size > 1


def test_scene_extras_made_beside_the_surface(monkeypatch):
    """With two readers and room in the 3D cache the scene's floor, volume layer, arrows
    and streamlines are made on the layer threads while its surface is, as made inline."""
    import threading
    from atmo3d.api import maps
    from atmo3d.api import streams
    from atmo3d.core import volume3d
    from atmo3d.registry import Registry
    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    seeds = streams.Seeds.model_validate(dict(frame="ground", n=4, z=1, box=[-5, 5, -4, 4]))
    args = (7, "", 0, "winterp", 0)
    options = dict(mode="scene", iso=5., floor="dbz", fog="dbz", opacity=.6, arrows="ground", seeds=seeds)
    expected_head, expected = maps.compute_map(*Registry(DEMO, 4.0, 1).get(), *args, **options)
    where = []
    for module, name in ((volume3d, "floor_surface"), (volume3d, "grid_volume"),
                         (volume3d, "surface_vectors"), (streams, "trace")):
        def spy(*a, _f=getattr(module, name), **k):
            where.append(threading.current_thread().name)
            return _f(*a, **k)
        monkeypatch.setattr(module, name, spy)
    head, arrays = maps.compute_map(*Registry(DEMO, 4.0, 2).get(), *args, **options)
    assert len(where) == 4 and all(n.startswith("atmo3d-layers") for n in where)
    assert {k: head[k] for k in ("floorShape", "shells", "stream_count", "stream_edges")} == \
        {k: expected_head[k] for k in ("floorShape", "shells", "stream_count", "stream_edges")}
    for (name, a), (other, b) in zip(arrays, expected, strict=True):
        assert name == other
        np.testing.assert_array_equal(a, b)
