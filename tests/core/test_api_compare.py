"""References, ensembles and linked runs: what a page compares its run with."""
import json
import os

import numpy as np
import pytest

from api_demo import DEMO, client, unpack  # noqa: F401

pytest.importorskip("fastapi")


def test_linked_map_and_events(client):
    with client.websocket_connect("/api/events/trial") as socket:
        response = client.get("/api/map?t=6&mode=linked&session=trial&rev=3&ck=10")
        assert response.status_code == 200
        for stage in ("fill", "contour", "packing"):
            assert socket.receive_json() == {"rev": 3, "stage": stage}
    head, arrays = unpack(response.content)
    assert head["t"] == 6 and head["layers"][1]["palette"]
    assert all("digits" not in item for item in head["arrays"])
    assert arrays["contour:values"].shape == arrays["fill:values"].shape
    assert client.get("/api/map?t=6&mode=scene&contour=cref").status_code == 422


def test_percent_change_masks_missing_and_zero():
    from atmo3d.api.maps import difference

    baseline = np.array([2., -2., 0., np.nan, 3.])
    actual = difference(np.array([3., -1., 1., 2., np.nan]), baseline, True)
    np.testing.assert_allclose(actual, [50., -50., np.nan, np.nan, np.nan])


def test_paired_series(client):
    from fastapi.testclient import TestClient

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    run = local.get("/api/run").json()
    source = run["source"]
    url = "/api/reference/series"
    query = dict(source=source, reference_id=source, field="dbz", level=5, start=6,
                 statistic="max", threshold=0, percent=False)
    assert client.post(url, json=query).status_code == 403
    assert local.post("/api/reference", params=dict(source_id=source, folder=run["path"])).is_success
    assert local.post(url, json=dict(query, reference_id="old")).status_code == 409
    fixed = dict(query, reference_t=6)
    assert local.post(url, json=dict(fixed, events=[7, 6])).status_code == 422
    expected = local.post("/api/series", json=query).json()
    data = local.post(url, json=fixed).json()
    assert data["members"] == [expected, [expected[0]] * len(expected)]
    assert data["values"][1] == pytest.approx(expected[1] - expected[0], abs=1e-5)
    relative = local.post(url, json=dict(query, events=[7, 0])).json()
    assert relative["matches"][1][:2] == [None, run["time_labels"][0]]
    assert relative["members"][1][0] is None and relative["values"][0] is None
    profile = local.post(url, json=dict(fixed, start=7, time_height=True)).json()
    assert len(profile["values"]) == len(expected) - 1 and len(profile["values"][0]) == run["nk"]
    assert profile["members"][0][0][5] == expected[1]
    assert profile["members"][1][0][5] == expected[0]
    assert profile["values"][0][5] == data["values"][1]
    gap = local.post(url, json=dict(query, events=[7, 0], time_height=True)).json()
    assert gap["members"][0][0][5] == expected[0]
    assert gap["members"][1][0] == gap["values"][0] == [None] * run["nk"]
    zeros = local.post(url, json=dict(query, statistic="above", threshold=1e6, percent=True)).json()
    assert zeros["members"][1][0] == 0 and zeros["values"][0] is None


def test_map_reference(client):
    from fastapi.testclient import TestClient

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    run = local.get("/api/run").json()
    selection = dict(folder=run["path"], source_id=run["source"])
    assert client.post("/api/reference", params=selection).status_code == 403
    assert local.post("/api/reference", params=dict(selection, folder="/unknown")).status_code == 409
    assert local.post("/api/reference", params=selection).json() == run
    params = dict(t=7, fk=5, contour="", source_id=run["source"])
    _, a = unpack(local.get("/api/map", params=params).content)
    _, b = unpack(local.get("/api/map", params=dict(params, t=6)).content)
    params["reference_id"] = run["source"]
    head, delta = unpack(local.get("/api/map", params=dict(params, reference_t=6)).content)
    np.testing.assert_allclose(delta["fill:values"], a["fill:values"] - b["fill:values"])
    layer = head["layers"][0]
    assert layer["lo"] == -layer["hi"] and layer["cmap"] == "RdBu_r" and layer["zero"]
    assert layer["hi"] < np.nanmax(np.abs(delta["fill:values"]))  # (99.5th percentile, as v2)
    assert run["time_labels"][6] in layer["label"]
    assert "pair" not in head and "pair:a" not in delta
    triple = dict(params, triptych=True, reference_t=6, shared_low=-5, shared_high=85,
                  shared_cmap="plasma", low=-30, high=30, view="-10,10,-5,5", maxpix=8)
    response = local.get("/api/map", params=triple)
    assert response.status_code == 200, response.text
    three, planes = unpack(response.content)
    pair, change, win = three["pair"], three["layers"][0], three["window"]
    assert pair["t"] == 6 and pair["time_label"] == run["time_labels"][6]
    assert (pair["lo"], pair["hi"], pair["cmap"]) == (-5, 85, "plasma")
    assert (change["lo"], change["hi"], change["cmap"]) == (-30, 30, "RdBu_r")
    crop = np.s_[win["j0"]:win["j1"]:win["stride"], win["i0"]:win["i1"]:win["stride"]]
    for key, original in [("pair:a", a), ("pair:b", b), ("fill:values", delta)]:
        np.testing.assert_array_equal(planes[key], original["fill:values"][crop])
    for bad in [dict(shared_high=-5), dict(shared_low="nan"), dict(mode="scene")]:
        assert local.get("/api/map", params=dict(triple, **bad)).status_code == 422
    assert local.get("/api/map", params=dict(t=7, triptych=True)).status_code == 422
    for anchors, sign in [([6, 5], "+"), ([8, 7], "-")]:
        frame, relative = unpack(local.get("/api/map", params=dict(params, events=anchors, triptych=True)).content)
        assert frame["pair"]["t"] == 6
        np.testing.assert_array_equal(relative["pair:b"], b["fill:values"])
        np.testing.assert_allclose(relative["fill:values"], delta["fill:values"])
        assert f"event {sign}600 s" in frame["layers"][0]["label"]
    assert local.get("/api/map", params=dict(params, events=[1, 0], t=0)).status_code == 422
    assert local.get("/api/map", params=dict(params, events=[1, 0], reference_t=0)).status_code == 422
    head, pct = unpack(local.get("/api/map", params=dict(params, percent=True, triptych=True)).content)
    assert head["pair"]["units"] == "dBZ"
    np.testing.assert_array_equal(pct["pair:a"], a["fill:values"])
    np.testing.assert_array_equal(pct["pair:b"], a["fill:values"])
    assert head["layers"][0]["units"] == "%"
    values = a["fill:values"]
    np.testing.assert_allclose(pct["fill:values"], np.where(np.isfinite(values) & (values != 0), 0., np.nan))
    assert local.get("/api/map", params=dict(params, reference_id="old")).status_code == 409
    assert local.get("/api/map", params=dict(params, reference_t=-1)).status_code == 404


def test_reference_alignment(client):
    from fastapi.testclient import TestClient

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    run = local.get("/api/run").json()
    selection = dict(source_id=run["source"], folder=run["path"])
    assert local.post("/api/reference", params=selection).is_success
    ids = dict(source_id=run["source"], reference_id=run["source"])
    url = "/api/reference/tracks"
    x, y = run["xh"], run["yh"]
    track = dict(path=run["path"], model=run["model"], times=run["times"],
                 fixes={"6": dict(x=x[2], y=y[1]), "7": dict(x=x[1], y=y[2])})
    assert client.post(url, params=ids, json=[track]).status_code == 403
    assert local.post(url, params=ids, json=[dict(track, times=[-1])]).status_code == 422
    assert local.post(url, params=ids, json=[track, track]).status_code == 422
    aligned = local.post(url, params=ids, json=[track])
    assert aligned.is_success, aligned.text
    query = dict(ids, t=7, fk=5, contour="", triptych=True, events=[7, 6])
    _, native = unpack(local.get("/api/map", params=query).content)
    query["alignment_id"] = aligned.json()["id"]
    head, shifted = unpack(local.get("/api/map", params=query).content)
    assert "Δi -1, Δj +1" in head["alignment"]
    np.testing.assert_array_equal(shifted["pair:a"], native["pair:a"])
    b = shifted["pair:b"]
    np.testing.assert_array_equal(b[1:, :-1], native["pair:b"][:-1, 1:])
    assert np.isnan(b[0]).all() and np.isnan(b[:, -1]).all()
    np.testing.assert_allclose(shifted["fill:values"], native["pair:a"] - b)
    for t in (6, 8):
        head, gap = unpack(local.get("/api/map", params=dict(query, t=t)).content)
        assert "Missing storm fix" in head["alignment"]
        assert np.isnan(gap["pair:b"]).all() and np.isnan(gap["fill:values"]).all()
    assert local.post("/api/reference", params=selection).is_success
    assert local.get("/api/map", params=query).status_code == 409


def test_linked_dataset(client, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    run = local.get("/api/run").json()
    for name in ("namelist.input", "cm1out_000001.nc", "cm1out_000002.nc"):
        (tmp_path / name).symlink_to(os.path.abspath(os.path.join(DEMO, name)))
    monkeypatch.setattr("atmo3d.config.scan_runs", lambda: ([str(tmp_path)], True))
    local.get("/api/datasets")
    query = dict(source_id=run["source"], panel_folder=str(tmp_path), t=0, fill="dbz", contour="")
    assert client.get("/api/map", params=query).status_code == 403
    for change, status in [({"source_id": "old"}, 409), ({"panel_folder": "/unknown"}, 409),
                           ({"mode": "scene"}, 422), ({"t": 2}, 204)]:
        assert local.get("/api/map", params={**query, **change}).status_code == status
    reply = local.get("/api/map", params=query)
    assert reply.status_code == 200, reply.text
    head, data = unpack(reply.content)
    assert head["panel_folder"] == str(tmp_path) and head["panel_t"] == 0
    assert head["source"] == run["source"] != head["panel_source"]
    params = dict(source_id=run["source"], folder=str(tmp_path))
    assert client.get("/api/panel-times", params=params).status_code == 403
    assert local.get("/api/panel-times", params=dict(params, folder="/unknown")).status_code == 409
    axis = local.get("/api/panel-times", params=params).json()
    assert axis["times"] == run["times"][:2]
    assert axis["time_labels"] == run["time_labels"][:2]
    a, b, c = run["times"][:3]
    shifted = dict(query, panel_events=[a, b], panel_tolerance=0)
    matched, _ = unpack(local.get("/api/map", params=shifted).content)
    assert matched["t"] == 0 and matched["panel_t"] == 1
    assert matched["panel_events"] == [a, b] and matched["panel_target"] == matched["time"] == b
    near = dict(query, t=2, panel_tolerance=c-b)
    matched, _ = unpack(local.get("/api/map", params=near).content)
    assert matched["panel_target"] == c and matched["time"] == b
    assert local.get("/api/map", params=dict(near, panel_tolerance=0)).status_code == 204
    for change in (dict(panel_tolerance=-1), dict(panel_events=[a]), dict(panel_events=[a, c])):
        assert local.get("/api/map", params={**query, **change}).status_code == 422
    overlay, _ = unpack(local.get("/api/map", params=dict(query, fill=run["contour"])).content)
    assert overlay["panel_source"] == head["panel_source"]
    del query["panel_folder"]
    original, values = unpack(local.get("/api/map", params=query).content)
    assert "panel_folder" not in original
    np.testing.assert_allclose(values["fill:values"], data["fill:values"])


def test_ensemble_map(client, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    # Exercise the parallel member path even on the one-reader demo fixture.
    monkeypatch.setattr("atmo3d.api.routes.plots.ahead_width", lambda *a, **kw: 2)

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    run = local.get("/api/run").json()
    for name in ("namelist.input", "cm1out_000001.nc", "cm1out_000002.nc"):
        (tmp_path / name).symlink_to(os.path.abspath(os.path.join(DEMO, name)))
    monkeypatch.setattr("atmo3d.config.scan_runs", lambda: ([str(tmp_path)], True))
    local.get("/api/datasets")
    params = dict(source_id=run["source"])
    assert local.post("/api/ensemble", params=params, json=[run["path"]]).status_code == 422
    assert local.post("/api/ensemble", params=params, json=["/unknown"]).status_code == 409
    selection = local.post("/api/ensemble", params=params, json=[str(tmp_path)]).json()
    request = dict(source=run["source"], ensemble_id=selection["id"], field="dbz", level=0,
                   statistic="max", threshold=0, start=1, minimum=2, center="mean", band="p10p90")
    endpoint = "/api/ensemble/series"
    assert client.post(endpoint, json=request).status_code == 403
    assert local.post(endpoint, json=dict(request, ensemble_id="old")).status_code == 409
    result = local.post(endpoint, json=request).json()
    assert result["counts"][:2] == [2, 1]
    assert result["members"][1][1] is None and result["members"][0][1] is not None
    assert result["values"][:2] == [result["members"][0][0], None]
    assert result["low"][1] is None and result["high"][1] is None
    excluded = dict(source=run["source"], field="dbz", level=0, statistic="above",
                    threshold=0, op="gt", cutoff=100)
    filtered = local.post(endpoint, json=dict(request, subset=excluded)).json()
    assert not any(filtered["counts"])
    params.update(ensemble_id=selection["id"], contour="", stat="count", t=0)
    head, values = unpack(local.get("/api/map", params=params).content)
    assert head["layers"][0]["units"] == "members"
    assert values["fill:values"].max() == 2

    anchors = [2, 0]
    shifted_series = local.post(endpoint, json=dict(request, events=anchors)).json()
    assert shifted_series["counts"][:4] == [1, 2, 2, 1]
    assert shifted_series["matches"][1][:4] == [None, *selection["labels"][0], None]
    for t in range(1, 5):
        frame, counts = unpack(local.get("/api/map", params=dict(params, t=t, events=anchors)).content)
        assert counts["fill:values"].max() == shifted_series["counts"][t - 1]
        decision = frame["layers"][0]["decisions"][1]
        assert decision.get("time") == shifted_series["matches"][1][t - 1]
    for invalid in ([0], [0, 2], [-1, 0]):
        assert local.get("/api/map", params=dict(params, events=invalid)).status_code == 422
        assert local.post(endpoint, json=dict(request, events=invalid)).status_code == 422

    tracks = dict(source_id=run["source"], ensemble_id=selection["id"])
    url = "/api/ensemble/tracks"
    fix = dict(x=run["xh"][0], y=run["yh"][0])
    saved = dict(path=run["path"], model=run["model"], times=run["times"], fixes={"0": fix})
    assert local.post(url, params=tracks, json=[dict(saved, times=[-999])]).status_code == 422
    assert local.post(url, params=tracks, json=[saved, saved]).status_code == 422
    seed_url = "/api/ensemble/track"
    seed = dict(source=run["source"], ensemble_id=selection["id"], point=dict(x=run["xh"][run["ni"]//2],
                y=run["yh"][run["nj"]//2]), t=2, start=1, end=3, events=anchors)
    assert client.post(seed_url, json=seed).status_code == 403
    assert local.post(seed_url, json=dict(seed, ensemble_id="old")).status_code == 409
    assert local.post(seed_url, json=dict(seed, start=3)).status_code == 422
    actual = local.post(seed_url, json=dict(seed, start=2, end=2))
    assert actual.status_code == 200, actual.text
    assert all("1 fix" in row for row in actual.json()["summary"])
    calls = []

    def independent(member, t, x, y, opts, fields):
        calls.append((member.path, t, opts["t_from"], opts["t_to"]))
        assert opts["snap"] and fields.run is member
        assert (opts["kernel"], opts["fix"], opts["cutoff"]) == ("gauss", "centroid", 60)
        return {t: dict(x=float(member.xh[0 if t else -1]), y=y, source="auto")}

    with monkeypatch.context() as patch:
        seed.update(kernel="gauss", fix="centroid", cutoff=60)
        patch.setattr("atmo3d.core.track.track", independent)
        response = local.post(seed_url, json=seed)
        assert response.status_code == 200, response.text
        generated = response.json()
        assert calls == [(run["path"], 2, 1, 3), (str(tmp_path), 0, 0, 1)]
        assert len(generated["summary"]) == 2
        assert local.post(seed_url, json=dict(seed, metric="missing")).status_code == 422
        centered = dict(params, alignment_id=generated["id"], t=2, events=anchors)
        _, counts = unpack(local.get("/api/map", params=centered).content)
        row = counts["fill:counts"][run["nj"]//2]
        assert row[0] == row[-1] == 1 and row[run["ni"]//2] == 2
        missing = local.post(seed_url, json=dict(seed, events=None)).json()
        assert missing["summary"][1] == "No matching seed output"
    token = local.post(url, params=tracks, json=[saved]).json()["id"]
    aligned = dict(params, alignment_id=token, stat="prob", minimum_percent=50, threshold=-1e8)
    head, shifted = unpack(local.get("/api/map", params=aligned).content)
    import io
    import xarray as xr

    export = dict(aligned, netcdf=True, maxpix=1, view="0,1,0,1")
    assert client.get("/api/map", params=export).status_code == 403
    response = local.get("/api/map", params=export)
    assert response.headers["content-type"] == "application/x-netcdf"
    with xr.open_dataset(io.BytesIO(response.content), engine="scipy") as ds:
        assert ds["product"].shape == (run["nj"], run["ni"])
        np.testing.assert_allclose(ds["product"], shifted["fill:values"], equal_nan=True)
        np.testing.assert_array_equal(ds["valid_count"], shifted["fill:counts"])
        np.testing.assert_allclose(ds["x"], run["xh"])
        np.testing.assert_allclose(ds["y_bounds"][:, 0], shifted["yf"][:-1], atol=1e-5)
        assert ds.attrs["alignment"] == "storm-centered"
        assert json.loads(ds.attrs["members_json"])[1]["status"] == "no storm fix"
    response = local.get("/api/map", params=dict(params, stat="mean", t=2, events=anchors, netcdf=True))
    with xr.open_dataset(io.BytesIO(response.content), engine="scipy") as ds:
        assert ds["valid_count"].max().item() == 2
        records = json.loads(ds.attrs["members_json"])
        assert records[1]["matched_seconds"] == records[1]["event_seconds"] == run["times"][0]
    assert head["layers"][0]["decisions"][1]["status"] == "no storm fix"
    assert not shifted["fill:counts"][:, :run["ni"] // 2].any()
    assert np.nanmax(shifted["fill:values"]) == 100
    _, masked = unpack(local.get("/api/map", params=dict(aligned, minimum_percent=51)).content)
    assert np.isnan(masked["fill:values"]).all()
    _, empty = unpack(local.get("/api/map", params=dict(aligned, stat="mean", t=1)).content)
    assert not empty["fill:counts"].any() and np.isnan(empty["fill:values"]).all()
    assert local.get("/api/map", params=dict(aligned, alignment_id="old")).status_code == 409
    params.update(t=7, stat="prob", threshold=5, minimum=2)
    head, values = unpack(local.get("/api/map", params=params).content)
    assert "1/2 matched" in head["layers"][0]["label"]
    assert np.isnan(values["fill:values"]).all()
    assert local.get("/api/map", params=dict(params, minimum=3)).status_code == 422
    assert values["fill:counts"].max() == 1
    params.update(t=1, past_minutes=10, threshold=-1e8)
    box = ",".join(map(str, [run["xh"][0], run["xh"][-2], run["yh"][0], run["yh"][-1]]))
    _, values = unpack(local.get("/api/map", params=dict(params, region_box=box)).content)
    assert np.all(values["fill:counts"][:, :-1] == 2)
    assert np.all(values["fill:values"][:, :-1] == 100)
    assert np.isnan(values["fill:values"][:, -1]).all()
    assert local.get("/api/map", params=dict(params, region_box=box, radius_km=1)).status_code == 422
    assert local.get("/api/map", params=dict(params, past_minutes=-1)).status_code == 422


    rule = dict(source=run["source"], field=run["fill"], level=0, statistic="above",
                threshold=-1e8, op="ge", cutoff=100)
    params.update(subset=json.dumps(rule), t=7, minimum=1)
    head, values = unpack(local.get("/api/map", params=params).content)
    assert head["layers"][0]["decisions"] == [
        dict(status="included", value=100), dict(status="no matching output")]
    assert values["fill:counts"].max() == 1
    params.update(t=1, subset=json.dumps(dict(rule, op="gt")))
    head, values = unpack(local.get("/api/map", params=params).content)
    assert "0/2 selected" in head["layers"][0]["label"]
    assert np.isnan(values["fill:values"]).all()
    assert not values["fill:counts"].any()
    params.update(stat="count", past_minutes=0)
    _, values = unpack(local.get("/api/map", params=params).content)
    assert not values["fill:values"].any()
    params.update(subset=json.dumps(dict(rule, level=run["nk"])))
    assert local.get("/api/map", params=params).status_code == 422


def test_subset_can_exclude_primary(client):
    from types import SimpleNamespace
    from atmo3d.api.maps import compute_map
    from atmo3d.registry import Registry

    run, fields = Registry(DEMO, 1., 1).get()
    other = SimpleNamespace(fields=SimpleNamespace(plane=lambda *args: np.full((run.nj, run.ni), 7.)))
    options = dict(stat="mean", decisions=[dict(status="excluded"), dict(status="included")])
    _, arrays = compute_map(run, fields, 0, "dbz", 0, "", 0,
                            ensemble=([(other, [0])], options, 2))
    assert np.all(dict(arrays)["fill:values"] == 7.)


def test_probability_windows():
    from atmo3d.api.probability import events, trailing

    assert list(trailing([0, 17, 60, 77, 90], 3, 1)) == [1, 2, 3]
    a = np.array([[np.nan, 3., 0.], [np.nan, np.nan, np.nan]])
    b = np.array([[np.nan, 3., 1.], [np.inf, np.nan, -1.]])
    hit, valid = events([a, b], 1., True, spacing=(2., 1.), radius=1.)
    np.testing.assert_array_equal(hit, [[True, True, True], [False, False, False]])
    np.testing.assert_array_equal(valid, [[True, True, True], [False, True, True]])
    hit, valid = events([a, b], 0., False)
    np.testing.assert_array_equal(hit, [[False, False, False], [False, False, True]])
    assert not valid[1, 0]
    hit, valid = events([a, b], 3., True, region=np.s_[:, :2])
    assert not hit.any()
    np.testing.assert_array_equal(valid, [[True, True, False], [True, True, False]])


def test_member_interval_includes_intermediate_native_times():
    from types import SimpleNamespace
    from atmo3d.api.tracking import MemberSeed

    query = MemberSeed(source="a", ensemble_id="g", point=dict(x=0, y=0), t=1, start=0, end=2)
    primary = SimpleNamespace(times=[0, 60, 180])
    member = SimpleNamespace(times=[0, 240, 270, 300, 360, 420, 450])
    assert query.interval(primary, member, 3) == (1, 5)


def test_composite_centers_independent_tracks():
    from atmo3d.api.tracking import MemberTrack
    from atmo3d.core.swath import shifted

    info = dict(xh=[-2, -1, 0, 1, 2], yh=[-2, 0, 2], model="demo", uniform_grid=True, times=[0, 60])
    for i, j in [(1, 0), (3, 2)]:
        fix = dict(x=info["xh"][i], y=info["yh"][j])
        track = MemberTrack(path="demo", model="demo", times=[0], fixes={0: fix})
        offsets = track.offsets(info)
        assert 1 not in offsets
        plane = np.zeros((3, 5))
        plane[j, i] = 10
        centered = shifted(plane, *offsets[0])
        assert centered[1, 2] == 10 and np.isfinite(centered).sum() == 8


def test_ensemble_series_bands():
    from atmo3d.api.regional import EnsembleSeries

    query = EnsembleSeries(source="a", ensemble_id="group", field="w", level=0, statistic="max",
                           threshold=0, start=0, minimum=2, center="median", band="p25p75")
    rows = [[0, None, None], [2, 7, None], [10, None, None]]
    data = query.summarize(rows)
    assert data["values"] == [2, None, None]
    assert data["counts"] == [3, 1, 0]
    assert data["low"] == [1, None, None] and data["high"] == [6, None, None]
    query.center, query.band = "mean", "none"
    data = query.summarize(rows)
    assert data["values"] == [4, None, None] and "low" not in data and "high" not in data


def test_track_interchange_and_smoothing():
    from types import SimpleNamespace
    from atmo3d.api.tracking import Edit

    run = SimpleNamespace(times=[0., 100., 300., 400., 500.], umove=4., vmove=-2.)
    snapshot = SimpleNamespace(run=run, info=dict(track_metrics={"W": "w"}, extent=[-10, 10]*2))

    def edit(action, fixes=None, **kwargs):
        request = Edit(source="demo", t=0, action=action, fixes=fixes or {}, **kwargs)
        return request.apply(snapshot, lambda snap, t: None)

    text = ("# example\nstorm time_s x_ground_km y_ground_km\n"
            "A 0 0 0\nA 100 1.4 1.8\nA 300 4.2 -0.6\nA 500 7 -1\nB 0 3 3\n")
    with pytest.raises(ValueError, match="Choose a storm"):
        edit("import", text=text)
    original = edit("import", text=text, storm="A")
    assert original[1]["x"] == pytest.approx(1)
    assert original[1]["source"] == "loaded"
    for fmt in ("csv", "txt"):
        saved = edit(fmt, original)["text"]
        restored = edit("import", text=saved)
        assert restored.keys() == original.keys()
        for t, fix in original.items():
            assert restored[t]["source"] == fix["source"]
            for key in fix.keys() - {"source"}:
                assert restored[t][key] == pytest.approx(fix[key])
    result = edit("smooth", original)
    assert set(result) == {0, 1, 2, 4}
    assert result[1]["x"] == pytest.approx(1)
    assert result[1]["y"] == 1 and original[1]["y"] == 2
    assert result[0]["motion"] != original[0]["motion"]
    assert result[4] == original[4] and "motion" not in result[4]
    for rows in ("-1 1 2", "0 1 2\n0 2 3", "1 20 0"):
        with pytest.raises(ValueError):
            edit("import", text="time_index x_km y_km\n" + rows)


def test_product_figures(client, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atmo3d.figures import spec as fg

    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    run = local.get("/api/run").json()
    for name in ("namelist.input", "cm1out_000001.nc", "cm1out_000002.nc"):
        (tmp_path / name).symlink_to(os.path.abspath(os.path.join(DEMO, name)))
    folder = str(tmp_path)
    monkeypatch.setattr("atmo3d.config.scan_runs", lambda: ([folder], True))
    local.get("/api/datasets")
    params = dict(source_id=run["source"])
    other = local.post("/api/reference", params=dict(params, folder=folder)).json()
    group = local.post("/api/ensemble", params=params, json=[folder]).json()
    frame = dict(version=1, source=run["source"], t=1, time=run["times"][1],
                 box=[-10, 10, -5, 5], fill=dict(field="dbz", k=0, lo=-50, hi=100))
    comparison = dict(source=other["source"])
    ensemble = dict(id=group["id"], folders=[folder], stat="mean")

    def load(**product):
        response = local.post("/api/figure", json=dict(frame, **product))
        assert response.status_code == 200, response.text
        path = tmp_path / "product.json"
        path.write_bytes(response.content)
        doc = fg.load_spec(str(path))
        assert [r["path"] for r in doc["runs"]] == [run["path"], folder]
        assert len(doc["panels"]) == 1
        fill, = doc["layers"].values()
        assert fill.get("mask_below") is None
        return doc, fill

    doc, fill = load(comparison=comparison)
    assert fill["minus"]["run"] == doc["runs"][1]["id"]
    assert fill["minus"]["time_s"] == other["times"][1]
    assert not fill["minus"]["percent"]
    _, fill = load(comparison=dict(comparison, t=0, percent=True))
    assert fill["minus"]["time_s"] == other["times"][0]
    grid = dict(x=np.arange(2), y=np.arange(1))
    delta = fg.subtract(dict(grid, L0=np.array([[3., 1.]])), dict(grid, L0=np.array([[2., 0.]])),
                        0, percent=fill["minus"]["percent"])
    np.testing.assert_allclose(delta["L0"], [[50, np.nan]])
    _, fill = load(comparison=dict(comparison, events=[1, 0]))
    assert fill["minus"]["time_s"] == other["times"][0]
    doc, fill = load(ensemble=dict(ensemble, minimum_percent=75, events=[1, 0]))
    assert doc["runs"][0]["t0_min"] == frame["time"] / 60
    assert fill["ens"]["stat"] == "mean" and fill["ens"]["minimum"] == 2
    _, fill = load(ensemble=dict(ensemble, stat="prob", threshold=5, above=False))
    assert fill["ens"]["stat"] == "prob"
    np.testing.assert_allclose(fg.member_statistic([[4, 6], [5, 3]], fill["ens"]), [50, 50])
    for stat in ("percentile", "iqr", "count"):
        _, fill = load(ensemble=dict(ensemble, stat=stat, percentile=80))
        assert fill["ens"]["stat"] == stat and fill["ens"]["percentile"] == 80

    for change, message in [
        (dict(comparison=comparison, ensemble=ensemble), "either comparison or ensemble"),
        (dict(comparison=dict(comparison, alignment="a")), "storm alignment"),
        (dict(comparison=dict(comparison, triptych=True)), "triptych"),
        (dict(comparison=dict(comparison, source="old")), "comparison dataset"),
        (dict(comparison=dict(comparison, t=999)), "reference output"),
        (dict(comparison=dict(comparison, t=0, events=[0, 0])), "fixed or event"),
        (dict(ensemble=dict(ensemble, alignment="a")), "storm alignment"),
        (dict(ensemble=dict(ensemble, events=[0])), "one event"),
        (dict(ensemble=dict(ensemble, events=[0, 999])), "Unavailable event"),
        (dict(ensemble=dict(ensemble, id="old")), "ensemble again"),
        (dict(ensemble=dict(ensemble, folders=["other"])), "ensemble again"),
        (dict(ensemble=dict(ensemble, minimum=3)), "coverage"),
        (dict(ensemble=dict(ensemble, subset="filter")), "member subset"),
        (dict(ensemble=dict(ensemble, stat="prob", region=frame["box"])), "regional probability"),
        (dict(ensemble=dict(ensemble, stat="prob", radius=1)), "radius"),
        (dict(ensemble=dict(ensemble, stat="prob", minutes=5)), "trailing probability"),
        (dict(ensemble=ensemble, overlays=[dict(frame["fill"], opacity=.5)]), "overlays"),
    ]:
        response = local.post("/api/figure", json=dict(frame, **change))
        assert response.status_code == 422 and message in response.json()["detail"], response.text
