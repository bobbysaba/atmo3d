"""Soundings and the volumes read ahead for them (/api/soundings, /api/preload)."""
import os

import numpy as np
import pytest

from api_demo import DEMO, client  # noqa: F401

pytest.importorskip("fastapi")


# time_reads wraps load_volumes on the client instance. Spy on its unwrapped delegate.
def test_sounding_preload(client, monkeypatch):
    from fastapi.testclient import TestClient
    from atmo3d.core.run import Run

    params = dict(source=client.get("/api/run").json()["source"], t=0)
    url = "/api/soundings/preload"
    assert client.post(url, params=params).status_code == 403
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    assert local.post(url, params=dict(params, source="old")).status_code == 409
    assert local.post(url, params=dict(params, t=-1)).status_code == 404
    budgets, reads = [], []

    def fits(run, size):
        budgets.append(size)
        return size <= budgets[0]

    def load(run, names, t, progress, cancelled):
        reads.append(t)
        return not cancelled()

    monkeypatch.setattr(Run, "fits", fits)
    monkeypatch.setattr(Run, "_load_volumes", load)
    assert local.post(url, params=params).json() is True
    assert local.post(url, params=dict(params, t=1, ahead=True)).json() is False
    assert budgets[1] == 2 * budgets[0] and reads == [0]


def test_field_preload(client, monkeypatch):
    # A section's field: its native inputs load at t, and ahead only within half the cache.
    from fastapi.testclient import TestClient
    from atmo3d.core.run import Run

    info = client.get("/api/run").json()
    url, params = "/api/preload", dict(source=info["source"], t=0)
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    three = [f["name"] for f in info["fields"] if f["ndim"] == 3]
    two = [f["name"] for f in info["fields"] if f["ndim"] == 2]
    assert client.post(url, params=dict(params, fields=three[0])).status_code == 403
    assert local.post(url, params=dict(params, fields="no_such_field")).status_code == 404
    budgets, reads = [], []

    def fits(run, size):
        budgets.append(size)
        return size <= budgets[0]

    def load(run, names, t, progress, cancelled):
        reads.append((t, list(names)))
        return not cancelled()

    monkeypatch.setattr(Run, "fits", fits)
    monkeypatch.setattr(Run, "_load_volumes", load)
    if two:
        assert local.post(url, params=dict(params, fields=two[0])).json() is False
    assert local.post(url, params=dict(params, fields=three[0])).json() is True
    assert local.post(url, params=dict(params, fields=three[0], t=1, ahead=True)).json() is False
    assert budgets[1] == 2 * budgets[0] and len(reads) == 1
    assert reads[0][0] == 0 and reads[0][1]


def test_sounding_cache_budget(monkeypatch):
    from fastapi.testclient import TestClient
    from atmo3d.api import create_app
    from atmo3d.core.run import Run

    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    rows = []
    for budget in (0, 1):
        with TestClient(create_app(DEMO, budget, 1), base_url="http://localhost",
                        client=("127.0.0.1", 5007)) as local:
            local.headers["sec-fetch-site"] = "same-origin"
            info = local.get("/api/run").json()
            params = dict(source=info["source"], t=0)
            assert local.post("/api/soundings/preload", params=params).json() is bool(budget)
            with monkeypatch.context() as patch:
                def unexpected(*args, **kwargs):
                    pytest.fail("Wrong sounding read path for cache budget")

                patch.setattr(Run, "_load_volumes", unexpected)
                if budget:
                    patch.setattr(Run, "read_box", unexpected)  # single-reader read_boxes delegates here
                for i in (5, 6):
                    point = dict(t=0, x=info["xh"][i], y=info["yh"][5])
                    result = local.post("/api/soundings", json=dict(
                        source=info["source"], points=[point], render="motion"))
                    assert result.status_code == 200, result.text
                    rows.append(result.json()["rows"])
    assert rows[:2] == rows[2:]


def test_neighboring_soundings_share_tile(client, monkeypatch):
    from atmo3d.core.run import Run

    from fastapi.testclient import TestClient
    from atmo3d.api import create_app

    reads = []
    read = Run.read_boxes

    def count(self, names, t, *box):
        reads.append(t)
        return read(self, names, t, *box)

    monkeypatch.setattr(Run, "read_boxes", count)
    local = TestClient(create_app(DEMO, 0, 1))
    info = local.get("/api/run").json()
    for t, i in [(0, 5), (0, 6), (1, 6), (1, -1)]:
        point = dict(t=t, x=info["xh"][i], y=info["yh"][-1])
        response = local.post("/api/soundings", json=dict(source=info["source"], points=[point], render="motion"))
        assert response.status_code == 200
    assert reads == [0, 1, 1]


def test_sounding_blocks_share_readers_and_keep_chunks_whole():
    from atmo3d.core.run import level_blocks

    blocks = level_blocks((115, 1280, 1280), 4, 5, 4, tasks_per_reader=5)
    assert blocks == [(0, 32), (32, 64), (64, 96), (96, 115)]
    assert level_blocks((44, 80, 80), 1, 5, 4, tasks_per_reader=5) == [(0, 44)]


def test_sounding_waits_for_existing_volume():
    import threading
    from types import SimpleNamespace
    from atmo3d.core.run import Run

    class Pending:
        def wait(self, timeout):
            assert not lock.locked()
            fields["th"] = "loaded"
            return True

    lock, fields = threading.Lock(), {}
    run = SimpleNamespace(_inflight_lock=lock, _inflight={("th", 1): Pending()},
                          cached=lambda name, t: fields.get(name))
    assert Run.cached_or_loading(run, "th", 0) is None
    assert Run.cached_or_loading(run, "th", 1) == "loaded"


def test_pinned_soundings_skip_volume_loads(client, monkeypatch):
    from atmo3d.core.run import Run

    info = client.get("/api/run").json()
    points = [dict(t=t, x=info["xh"][5], y=info["yh"][5]) for t in (0, 1)]
    monkeypatch.setattr(Run, "fits", lambda self, size: True)
    monkeypatch.setattr(Run, "_load_volumes", lambda *a, **kw: pytest.fail("Loaded pinned volumes"))
    result = client.post("/api/soundings", json=dict(source=info["source"], points=points, render="motion"))
    assert result.status_code == 200, result.text


def test_sounding_layers_and_motion(client, monkeypatch):
    import base64
    from atmo3d.api import soundings
    from atmo3d.core.run import Run

    info = client.get("/api/run").json()
    point = dict(t=0, x=info["xh"][5], y=info["yh"][5])
    body = dict(source=info["source"], points=[point], render="layers")
    chart = client.post("/api/soundings", json=body).json()
    assert chart["timing"]["profiles"] >= 0 and chart["timing"]["chart"] >= 0
    svg = base64.b64decode(chart["image"].split(",")[1])
    for kind in ("ml", "sb", "mu"):
        assert f'id="parcel-{kind}-'.encode() in svg

    def unexpected(*args, **kwargs):
        pytest.fail("Motion change reread the file or rebuilt the chart")

    monkeypatch.setattr(soundings, "render_chart", unexpected)
    monkeypatch.setattr(Run, "load_volumes", unexpected)
    monkeypatch.setattr(Run, "read_boxes", unexpected)
    monkeypatch.setattr(soundings, "sounding_wind10", unexpected)
    motion = client.post("/api/soundings", json=dict(body, render="motion", storm="lm")).json()
    assert "image" not in motion and motion["motions"] != chart["motions"]
    rows = {name: cells for name, *cells in motion["rows"]}
    assert rows["Storm motion used"] == rows["Bunkers LM"]


def test_sounding_comparison(client):
    info = client.get("/api/run").json()
    point = dict(t=0, x=info["xh"][5], y=info["yh"][5])
    box = [info["xh"][3], info["xh"][7], info["yh"][4], info["yh"][6]]
    body = dict(source=info["source"], points=[point, dict(point, t=6, box=box)])
    response = client.post("/api/soundings", json=body)
    assert response.status_code == 200, response.text[:200]
    data = response.json()
    assert data["image"].startswith("data:image/svg+xml;base64,")
    assert data["sizes"][0] == "1×1"
    assert data["sizes"][1] == "5×3"
    assert any(row[0] == "ML LFC" and len(row) == 4 for row in data["rows"])
    assert data["pressure"]["ML LFC"][-1] == "hPa"
    assert len(data["pressure"]["Effective inflow"]) == 3
    for key in ("parcel", "storm", "units"):
        assert client.post("/api/soundings", json={**body, key: "unknown"}).status_code == 422
    changed = client.post("/api/soundings", json=dict(body, parcel="mu", storm="lm", units="kt"))
    assert changed.status_code == 200
    rows = {name: cells for name, *cells in changed.json()["rows"]}
    assert rows["Storm motion used"] == rows["Bunkers LM"]
    assert rows["0–6 km shear"][-1] == "kt"
    zoom = client.post("/api/soundings", json={**body, "skew": [-5, 35, 1020, 700]})
    assert zoom.status_code == 200, zoom.text[:200]
    axes = zoom.json()["axes"]
    assert axes["hodo"] == data["axes"]["hodo"]
    skew = axes["skew"]
    left, top, right, bottom = skew["frame"]
    transform = np.array(skew["transform"])
    np.testing.assert_allclose(transform @ [left, bottom, 1], [-5, np.log10(1020)])
    np.testing.assert_allclose(transform @ [right, bottom, 1], [35, np.log10(1020)])
    assert (transform @ [left, top, 1])[1] == pytest.approx(np.log10(700))
    assert client.post("/api/soundings", json={**body, "hodo": [1, 1, 0, 5]}).status_code == 422
    body["points"] = [dict(point, box=[box[1], box[0], *box[2:]])]
    assert client.post("/api/soundings", json=body).status_code == 422
    body["points"] = [dict(point, x=info["extent"][1] + 1)]
    assert client.post("/api/soundings", json=body).status_code == 422


def test_domain_mean_reads_no_box(monkeypatch):
    """The whole domain, however large, is averaged without holding it as a box."""
    from fastapi.testclient import TestClient
    from atmo3d.api import create_app
    from atmo3d.core.run import Run

    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    means, boxes, calls = Run.mean_profiles, Run.read_boxes, []
    # (before the run opens: time_reads wraps the methods it finds then)
    monkeypatch.setattr(Run, "mean_profiles", lambda run, names, t, **kw: calls.append("mean") or means(run, names, t, **kw))
    monkeypatch.setattr(Run, "read_boxes", lambda run, *args: calls.append("box") or boxes(run, *args))
    with TestClient(create_app(DEMO, 0, 1), base_url="http://localhost") as local:
        info = local.get("/api/run").json()
        a, b, c, d = info["extent"]
        whole = dict(t=0, x=(a + b) / 2, y=(c + d) / 2, box=info["extent"])
        calls.clear()
        result = local.post("/api/soundings", json=dict(source=info["source"], points=[whole], render="motion"))
        assert result.status_code == 200, result.text
        assert result.json()["sizes"] == [f"{len(info['xh'])}×{len(info['yh'])}"] and calls == ["mean"]


def test_updraft_bridge_and_unequal_cells():
    from atmo3d.api.tracking import component

    w = np.array([[[5., np.nan, 6.]], [[7., 8., 9.]]])
    xf, yf = [0, 1, 3, 6], [0, 2]
    zf = np.array([0., 1., 4.])[:, None, None] * np.ones((1, 1, 3))
    assert component(w[0], (0, 0), 5, xf, yf) == dict(cells=1, peak=5, area=2)
    assert component(w, (0, 0, 0), 5, xf, yf, zf) == dict(
        cells=5, peak=9, volume=44, base=0, top=4)
    w[1, 0, 1] = 4
    assert component(w, (0, 0, 0), 5, xf, yf, zf)["volume"] == 8
    with pytest.raises(ValueError):
        component(w, (0, 0, 1), 5, xf, yf, zf)


def test_tracked_sounding_times(client):
    from atmo3d.core.sounding_plot import wind_dir_spd

    info = client.get("/api/run").json()
    point = dict(x=info["xh"][5], y=info["yh"][5])
    points = [dict(point, t=0, motion=[10, 3]), dict(point, t=6, motion=[-4, 8])]
    body = dict(source=info["source"], storm="track", points=points)
    response = client.post("/api/soundings", json=body)
    assert response.status_code == 200, response.text[:200]
    rows = {name: cells for name, *cells in response.json()["rows"]}
    assert rows["Storm motion used"] == [wind_dir_spd(10, 3, "m/s"), wind_dir_spd(-4, 8, "m/s"), "m/s"]
    assert "Bunkers RM" in rows and "Bunkers LM" in rows
    del points[1]["motion"]
    assert client.post("/api/soundings", json=body).status_code == 422


def test_tracked_moving_grid_frames():
    from types import SimpleNamespace

    from atmo3d.core import track, vectors, volume3d

    run = SimpleNamespace(umove=4., vmove=1., times=[0., 100.], storm_relative=True)
    fixes = {0: dict(x=0., y=0.), 1: dict(x=.6, y=.2)}
    motion = track.motion(run, fixes, window=0)[0]
    assert motion == (10., 3.)
    assert vectors.to_frame(run, 8., -2., "ground", motion) == (12., -1.)
    assert vectors.to_frame(run, 8., -2., "storm", motion) == (2., -4.)
    offset = volume3d.frame_offset(run, "storm", motion)
    assert (8. - offset[0], -2. - offset[1]) == (2., -4.)
