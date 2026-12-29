"""Values beside the map: series, distributions, parcels, storm tracks, pressure."""
import json

import numpy as np
import pytest

from api_demo import DEMO, client, unpack  # noqa: F401

pytest.importorskip("fastapi")


def test_parcel_history_budget():
    from types import SimpleNamespace
    from atmo3d.api.parcels import History, validate_ids
    from atmo3d.api.transfer import ParcelLayer

    pf = SimpleNamespace(nt=1000, n=5000)
    ids = list(range(2000))
    validate_ids(pf, History(source="demo", ids=ids).ids)
    assert ParcelLayer(ids=ids, name="Large", selected=0, sample=0).ids == ids
    with pytest.raises(ValueError, match="2000"):
        validate_ids(pf, ids + [2000])


def test_native_parcel_selection_and_history(client, tmp_path):
    from atmo3d.figures import spec as fg
    from atmo3d.core.services import parcels
    from atmo3d.registry import Registry

    info = client.get("/api/run").json()
    assert info["native_parcels"]
    run, fields = Registry(DEMO, 1.0, 1).get()
    pf = parcels.for_run(run, fields)
    ti = pf.index_before(run.times[6], tol=0)
    x, y, z = pf.positions(ti)
    i = np.flatnonzero(np.isfinite(x + y + z))[0]
    pick = dict(source=info["source"], t=6, x=float(x[i]), y=float(y[i]),
                radius=10, bottom=-1, top=50, cap=4)
    result = client.post("/api/parcels/select", json=pick)
    assert result.status_code == 200, result.text
    ids = result.json()["ids"]
    assert 0 < len(ids) <= 4 and result.json()["time"] == pf.times[ti]
    wide = dict(pick, radius=10000, bottom=-100, top=100, shape="box", half_y=10000, cap=3)
    pool = client.post("/api/parcels/select", json=wide).json()["ids"]
    assert len(pool) == 3
    subset = dict(wide, candidates=pool[1:], cap=1)
    refined = client.post("/api/parcels/select", json=subset).json()
    assert refined["matched"] == 2 and refined["ids"] == pool[1:2]
    for bad in ([], [-1], [pf.n], [0, 0]):
        assert client.post("/api/parcels/select", json=dict(subset, candidates=bad)).status_code == 422
    first = dict(wide, first=True, shape="sphere", center_z=0, sampling="random", seed=17)
    draws = [client.post("/api/parcels/select", json=first).json() for _ in range(2)]
    assert draws[0] == draws[1] and draws[0]["time"] == pf.times[0]
    for coord in ("x", "y"):
        subset.pop(coord)
    assert client.post("/api/parcels/select", json=subset).json() == refined
    choices = client.get("/api/parcels/choices", params=dict(source_id=info["source"])).json()
    assert choices["units"]["x"] == "km" and "mtime" not in choices["units"]
    assert choices["limit"] == min(10000, 2_000_000 // pf.nt)
    assert client.get("/api/parcels/choices", params=dict(source_id="old")).status_code == 409
    all_ids = dict(subset, cap=0, where=[dict(var="x", min=-10000, max=10000)])
    assert client.post("/api/parcels/select", json=all_ids).json()["ids"] == pool[1:]
    assert client.post("/api/parcels/select", json=dict(all_ids, cap=2000)).json()["ids"] == pool[1:]
    invalid = dict(pick, where=[dict(var="mtime", min=0)])
    assert client.post("/api/parcels/select", json=invalid).status_code == 422
    if "w" in pf.vars:
        invalid = dict(pick, where=[dict(var="w", min=2, max=1)])
        assert client.post("/api/parcels/select", json=invalid).status_code == 422
        valid = dict(pick, where=[dict(var="w", min=-1000)])
        filtered = client.post("/api/parcels/select", json=valid).json()
        assert np.all(pf.read("w", filtered["ids"], ti) >= -1000)
    body = dict(source=info["source"], ids=ids)
    head, arrays = unpack(client.post("/api/parcels/history", json=body).content)
    assert head["ids"] == ids
    assert "z" in head["available"]
    query = dict(body, variable="z", ids=ids[::-1])
    _, sample = unpack(client.post("/api/parcels/history", json=query).content)
    np.testing.assert_equal(sample["values"], pf.read("z", ids[::-1]))
    assert client.post("/api/parcels/history", json=dict(body, variable="missing_variable")).status_code == 422
    assert client.post("/api/parcels/tendency", json=dict(body, term="x")).status_code == 422
    frame = dict(version=1, source=info["source"], t=6, time=info["times"][6],
                 box=info["extent"], fill=dict(field=info["fill"], k=0, lo=0, hi=75),
                 parcels=dict(ids=ids, name="Core", selected=float(pf.times[ti]),
                              sample=float(pf.times[ti+1])))
    response = client.post("/api/figure", json=frame)
    assert response.status_code == 200, response.text
    saved = tmp_path / "parcels.json"
    saved.write_bytes(response.content)
    doc = fg.load_spec(str(saved))
    layer = next(item for item in doc["layers"].values() if item["type"] == "parcels")
    assert layer["ids"] == ids and not layer.get("rule") and not layer["interp"]
    assert layer["parcel_time"] == pf.times[ti+1] and layer["selection_time"] == pf.times[ti]
    assert layer["cmap"] == "Parcel height"
    for change in (dict(ids=[pf.n]), dict(ids=[0, 0]), dict(sample=info["times"][7])):
        bad = dict(frame, parcels=dict(frame["parcels"], **change))
        assert client.post("/api/figure", json=bad).status_code == 422
    for k in "xyz":
        np.testing.assert_equal(arrays[k], pf.read(k, ids))
    assert client.post("/api/parcels/select", json=dict(pick, sample=-1)).status_code == 422
    assert client.post("/api/parcels/history", json=dict(body, ids=[pf.n])).status_code == 422
    assert client.post("/api/parcels/history", json=dict(body, source="old")).status_code == 409


def test_pressure_local_and_reuse(client, monkeypatch):
    from fastapi.testclient import TestClient
    from atmo3d.core.services import pdecomp

    info = client.get("/api/run").json()
    params = dict(source_id=info["source"], t=1)
    url = "/api/pressure"
    assert client.post(url, params=params).status_code == 403
    calls = []

    def compute(run, t, write):
        calls.append((t, write))
        return dict(wrote=False, write_error="read-only")

    monkeypatch.setattr(pdecomp, "compute", compute)
    monkeypatch.setattr(pdecomp, "writable", lambda run, t: False)
    monkeypatch.setattr(pdecomp, "reusable", lambda run, t, write: bool(calls))
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    assert local.get(url, params=params).json()["capacity"] == 2
    assert local.post(url, params=dict(params, source_id="old")).status_code == 409
    assert local.post(url, params=dict(params, t=-1)).status_code == 404
    assert local.post(url, params=dict(params, write=True)).status_code == 403
    assert not local.post(url, params=params).json()["reused"]
    assert local.post(url, params=params).json()["reused"]
    monkeypatch.setattr(pdecomp, "writable", lambda run, t: True)
    failed = local.post(url, params=dict(params, write=True, redo=True))
    assert failed.status_code == 409 and "read-only" in failed.json()["detail"]
    assert calls == [(1, False), (1, True)]


def test_regional_statistics():
    from atmo3d.api.regional import Series

    info = dict(capabilities={"grid": True}, fields=[dict(name="thpert", ndim=3)],
                nk=2, xh=[-1, 0, 2, 6], yh=[0, 1, 2])
    query = Series(source="test", field="thpert", start=0, level=0, statistic="below",
                   threshold=-2, box=[0, 2, 1, 2])
    plane = np.array([[0, 0, 0, 0], [1, -2, -3, 1], [2, np.nan, 1, 2]])
    region = plane[query.region(info)]
    assert query.reduce(region) == pytest.approx(200 / 3)
    assert query.reduce(np.array([np.nan])) is None
    for stat, expected in [("max", 1), ("min", -3), ("mean", -4/3), ("above", 200/3)]:
        query.statistic = stat
        assert query.reduce(region) == pytest.approx(expected)
    query.box = [0.1, 1, 0, 1]
    with pytest.raises(ValueError, match="grid centers"):
        query.region(info)


def test_regional_series(client):
    from fastapi.testclient import TestClient
    info = client.get("/api/run").json()
    query = dict(source=info["source"], field="dbz", start=6, level=5, statistic="max", threshold=0)
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    response = local.post("/api/series", json=query)
    assert response.status_code == 200
    assert len(response.json()) == min(8, len(info["times"]) - 6)
    _, arrays = unpack(client.get("/api/map?t=6&fk=5&fill=dbz").content)
    assert response.json()[0] == pytest.approx(np.nanmax(arrays["fill:values"]), abs=0.1)
    assert local.post("/api/series", json=dict(query, level=info["nk"])).status_code == 422
    assert local.post("/api/series", json=dict(query, source="old")).status_code == 409
    # time–height (C5): one value per level at each output
    profile = local.post("/api/series", json=dict(query, time_height=True))
    assert profile.status_code == 200
    assert len(profile.json()) == len(response.json())
    column = profile.json()[0]
    assert len(column) == info["nk"] and column[5] == pytest.approx(response.json()[0])
    assert local.post("/api/series", json=dict(query, field="cref", time_height=True)).status_code == 422


@pytest.mark.parametrize("ask", [
    dict(field="winterp", level=5), dict(field="winterp", level=5, time_height=True, statistic="min"),
    dict(field="thpert", level="1.5km", box=[-20.03, 10.51, 3, 18.2], statistic="mean"),
    dict(field="zvort", level=3, box=[-20.03, 10.51, 3, 18.2], statistic="percentile", threshold=99),
    dict(field="zvort", level=0, time_height=True, statistic="percentile", threshold=5,
         follow=dict(radius=8, fixes={"6": dict(x=0, y=0), "9": dict(x=6, y=3)})),
    dict(field="cref", level=0), dict(field="uh01", level=0, box=[-20.03, 10.51, 3, 18.2])])
def test_series_engine_gives_the_maps_values(client, monkeypatch, ask):
    """core.series, used where it reads the same cells, against the planes the maps draw."""
    from fastapi.testclient import TestClient
    from atmo3d.api.regional import Series

    info = client.get("/api/run").json()
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    query = dict(dict(source=info["source"], start=5, statistic="max", threshold=0), **ask)
    made = []
    compute = Series.compute
    monkeypatch.setattr(Series, "compute", lambda *a: made.append(compute(*a)) or made[-1])
    fast = local.post("/api/series", json=query)
    assert fast.status_code == 200, fast.text
    assert made[0]  # (the engine made them, not the fallback)
    monkeypatch.setattr(Series, "recipe", lambda *a: None)
    slow = []
    while len(slow) < len(fast.json()):
        slow += local.post("/api/series", json=dict(query, start=5 + len(slow))).json()
    def flat(rows):
        return np.array([v for r in rows for v in (r if isinstance(r, list) else [r])], dtype=float)
    a, b = flat(fast.json()), flat(slow[:len(fast.json())])
    assert np.isfinite(a).any()
    np.testing.assert_allclose(a, b, rtol=2e-4, atol=1e-6)


def test_parallel_series_preserves_order(client, monkeypatch):
    import threading
    from fastapi.testclient import TestClient
    from atmo3d.api.regional import Series

    info = client.get("/api/run").json()
    query = dict(source=info["source"], field="dbz", start=0, level=0, statistic="max", threshold=0)
    second = threading.Event()

    def sample(self, fields, t, region):
        if t == 0:
            assert second.wait(5)
        if t == 1:
            second.set()
        return np.array([[float(t)]])

    monkeypatch.setattr(Series, "sample", sample)
    monkeypatch.setattr(Series, "recipe", lambda *a: None)  # (the maps' planes, not core.series)
    monkeypatch.setattr("atmo3d.api.routes.plots.ahead_width", lambda *a, **kw: 2)
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    assert local.post("/api/series", json=query).json() == list(range(8))


@pytest.mark.parametrize("width", [0, 1])
def test_cancelled_series_stops_read_ahead(width):
    import threading
    from atmo3d.core.run import Cancelled, ahead, reporting

    stopped = threading.Event()
    calls = []

    def sample(t):
        calls.append(t)
        stopped.set()
        return t

    with reporting(cancelled=stopped.is_set), pytest.raises(Cancelled):
        list(ahead(sample, range(5), width))
    assert calls == [0]


def test_disconnected_series_does_not_block_map(client, monkeypatch):
    import asyncio
    import threading
    from fastapi import HTTPException, Request
    from atmo3d.api.regional import Series

    info = client.get("/api/run").json()
    series = next(r.endpoint for r in client.app.routes if r.path == "/api/series")
    query = Series(source=info["source"], field="dbz", start=0, level=0, statistic="max", threshold=0)
    started, release = threading.Event(), threading.Event()
    calls = []

    def sample(self, fields, t, region):
        calls.append(t)
        started.set()
        assert release.wait(10)
        return np.array([[1.]])

    monkeypatch.setattr(Series, "sample", sample)
    monkeypatch.setattr(Series, "recipe", lambda *a: None)  # (the maps' planes, not core.series)

    async def exercise():
        import httpx
        scope = dict(type="http", path="/api/series", scheme="http", query_string=b"",
                     client=("127.0.0.1", 5007), headers=[(b"host", b"localhost"), (b"sec-fetch-site", b"same-origin")])
        disconnect = asyncio.Event()

        async def receive():
            await disconnect.wait()
            return {"type": "http.disconnect"}

        first = Request(scope, receive)
        task = asyncio.create_task(series(request=first, query=query))
        try:
            assert await asyncio.to_thread(started.wait, 5)

            listening, leave = asyncio.Event(), asyncio.Event()

            async def disconnected():
                listening.set()
                await leave.wait()
                return {"type": "http.disconnect"}

            second = Request(dict(scope, state={}), disconnected)
            pending = asyncio.create_task(series(request=second, query=query))
            await asyncio.wait_for(listening.wait(), 2)
            leave.set()
            with pytest.raises(HTTPException) as dropped:
                await asyncio.wait_for(pending, 2)
            assert dropped.value.status_code == 499
            assert not first.state.cancelled()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app), base_url="http://localhost") as browser:
                assert (await browser.get("/api/map?t=0&fill=dbz&contour=")).status_code == 200
            disconnect.set()
            await asyncio.sleep(0)
            assert first.state.cancelled()
        finally:
            release.set()
        with pytest.raises(HTTPException) as error:
            await task
        assert error.value.status_code == 499
        assert calls == [0]

    asyncio.run(exercise())


def test_regional_conditions_and_distribution():
    from types import SimpleNamespace
    from atmo3d.api.regional import Distribution, Series

    planes = {
        ("x", 0): np.array([[1, 2, 3, 4, 5, np.nan, 7]]),
        ("w", 1): np.array([[11, 10, 12, np.inf, 12, 11, 12]]),
        ("q", 0): np.array([[0, 0, 1, 0, 2, 0, np.nan]]),
    }
    fields = SimpleNamespace(run=SimpleNamespace(grid=True, nk=2),
                             plane=lambda name, t, mode, level: planes[name, level])
    info = dict(capabilities={"grid": True}, nk=2,
                fields=[dict(name=name, ndim=2 if name == "q" else 3) for name, _ in planes])
    spec = dict(field="x", level=0, source="test", conditions=[
        dict(field="w", level=1, op="gt", value=10),
        dict(field="q", level=0, op="le", value=1)])
    query = Distribution(t=0, **spec)
    result = query.summary(fields, query.region(info))
    assert result["n"] == sum(result["counts"]) == 2
    np.testing.assert_allclose(np.diff(result["edges"]), 0.05)
    assert result["quartiles"] == [1.5, 2, 2.5]
    assert result["mean"] == 2 and result["std"] == 1
    assert result["cdf"][-1] == 1 and np.all(np.diff(result["cdf"]) >= 0)
    assert max(result["density"]) > 0
    assert np.isnan(planes["x", 0][0, 5])
    series = Series(start=0, statistic="above", threshold=3, **spec)
    assert series.reduce(series.sample(fields, 0, series.region(info))) == 50
    from atmo3d.api.regional import PairedSeries
    planes["x", 1] = np.array([[3, 4, 5, 6, 7, 8, 9]])
    profile = PairedSeries(**series.model_dump(), reference_id="b", percent=False, time_height=True)
    assert profile.profile(fields, 0, profile.region(info), 2) == [50, 100]
    query.conditions[0].value = 11
    one = query.summary(fields, query.region(info))
    assert one["n"] == 1 and one["span"] == [2.5, 3.5]
    query.conditions[0].value = 12
    assert query.summary(fields, query.region(info)) == {"n": 0}
    query.conditions[1].level = 1
    with pytest.raises(ValueError, match="level"):
        query.region(info)


def test_regional_distribution_api(client):
    from fastapi.testclient import TestClient

    info = client.get("/api/run").json()
    query = dict(source=info["source"], field="dbz", level=5, t=6,
                 box=[info["xh"][3], info["xh"][7], info["yh"][4], info["yh"][6]])
    url = "/api/distribution"
    assert client.post(url, json=query).status_code == 403
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    result = local.post(url, json=query)
    assert result.status_code == 200
    assert result.json()["n"] == 15
    assert local.post(url, json=dict(query, source="old")).status_code == 409
    cond = dict(field="unknown", level=0, op="le", value=10)
    assert local.post(url, json=dict(query, conditions=[cond])).status_code == 422
    assert local.post(url, json=dict(query, conditions=[dict(cond, field="dbz", op="bad")])).status_code == 422


def test_bounded_track_edit(client):
    from fastapi.testclient import TestClient

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    info = local.get("/api/run").json()
    assert {"w", "field"} <= set(info["track_metrics"].values())
    a, b, c, d = info["extent"]
    seed = dict(x=(a+b)/2 + 0.013, y=(c+d)/2, source="manual")
    body = dict(source=info["source"], action="track", start=2, end=4, t=3,
                fixes={"0": seed, "3": seed, "6": seed})
    assert client.post("/api/track", json=body).status_code == 403
    result = local.post("/api/track", json=body)
    assert result.status_code == 200, result.text
    fixes = result.json()
    assert set(fixes) == {"0", "2", "3", "4", "6"}
    assert fixes["0"] == fixes["6"] == seed
    assert fixes["3"]["x"] == seed["x"] and fixes["3"]["source"] == "manual"
    assert fixes["2"]["source"] == "auto" and len(fixes["3"]["motion"]) == 2
    search = dict(body, kernel="gauss", smooth=1, fix="centroid", cutoff=65, whole=True)
    snapped = local.post("/api/track", json=dict(search, snap=True))
    assert snapped.status_code == 200, snapped.text
    assert snapped.json()["3"]["source"] == "auto"
    assert local.post("/api/track", json=search).json()["3"]["x"] == seed["x"]
    for invalid in (dict(kernel="bad"), dict(fix="bad"), dict(cutoff=100)):
        assert local.post("/api/track", json=dict(search, **invalid)).status_code == 422
    custom = dict(body, metric="field", field=info["fill"], sense="min")
    response = local.post("/api/track", json=custom)
    assert response.status_code == 200, response.text
    assert response.json()["3"]["x"] == seed["x"]
    assert local.post("/api/track", json=dict(custom, field="missing")).status_code == 422
    removed = local.post("/api/track", json=dict(body, action="delete", fixes=fixes)).json()
    assert "3" not in removed and all("motion" not in p for p in removed.values())
    assert local.post("/api/track", json=dict(body, start=4)).status_code == 422
    assert local.post("/api/track", json=dict(body, source="old")).status_code == 409


def test_tracked_winds(client):
    assert client.get("/api/run").json()["storm_winds"]
    params = dict(t=6, wk=3, wind="storm")
    for invalid in (dict(storm_u=1), dict(storm_u="nan", storm_v=2)):
        assert client.get("/api/map", params={**params, **invalid}).status_code == 422
    _, ground = unpack(client.get("/api/map?t=6&wk=3&wind=ground").content)
    for u, v in ((10, 3), (0, 0), (-4, 8)):
        response = client.get("/api/map", params=dict(params, storm_u=u, storm_v=v))
        assert response.status_code == 200, response.text[:100]
        _, arrays = unpack(response.content)
        for key, speed in (("u", u), ("v", v)):
            np.testing.assert_allclose(arrays[key], ground[key] - speed, atol=2e-6)
        np.testing.assert_array_equal(arrays["xc"], ground["xc"])
    scene = dict(t=6, mode="scene", arrows="storm", storm_u=0, storm_v=0,
                 stream=json.dumps(dict(frame="storm", n=4, z=1, box=[-5, 5, -4, 4])))
    _, stationary = unpack(client.get("/api/map", params=scene).content)
    scene.update(arrows="ground", stream=scene["stream"].replace("storm", "ground"))
    del scene["storm_u"], scene["storm_v"]
    _, reference = unpack(client.get("/api/map", params=scene).content)
    for key in ("arrows", "flow", "seeds"):
        np.testing.assert_allclose(stationary[key], reference[key], atol=1e-6)
