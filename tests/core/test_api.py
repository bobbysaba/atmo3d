"""The v3 service (atmo3d.api): the binary reply, the map and its sections, opening datasets."""
import json
import os
import struct

import numpy as np
import pytest

from api_demo import DEMO, client, unpack  # noqa: F401
from atmo3d.api.maps import faces, pack, window

pytest.importorskip("fastapi")


@pytest.mark.parametrize("delta", [False, True])
def test_shuffle_preserves_wire_bytes(delta):
    values = np.arange(32768, dtype=np.float32)
    values[:3] = [np.nan, -0., -2.5]
    layers = [dict(kind="contour", digits=0)]
    arrays = [("fill:values", values), ("contour:values", values), ("x", values[:2])]
    plain = pack(dict(layers=layers), arrays)
    shuffled = pack(dict(layers=layers), arrays, shuffle=True, delta=delta)
    header, _ = unpack(shuffled)
    assert [a.get("shuffled", False) for a in header["arrays"]] == [True, True, False]
    for item, width in zip(header["arrays"], (4, 2)):
        offset = 4 + 4 * item["offset"]
        start = offset + struct.unpack("<I", shuffled[:4])[0]
        original = offset + struct.unpack("<I", plain[:4])[0]
        raw = np.frombuffer(shuffled, np.uint8, values.size * width, start)
        words = raw.reshape(width, -1).T.copy().view(f"<u{width}").ravel()
        assert item.get("delta", False) == delta
        if delta:
            words = words.cumsum(dtype=words.dtype)
        assert words.tobytes() == plain[original:original + raw.size]


def test_hover_precision_and_alignment():
    layer = dict(kind="contour", digits=2)
    values = np.array([-0.125, 0.125, np.nan, -327.67, 327.67])
    arrays = [("contour:values", values), ("contour:pos", np.array([1.25]))]
    head, decoded = unpack(pack(dict(layers=[layer]), arrays))
    assert head["arrays"][0]["digits"] == 2
    np.testing.assert_allclose(decoded["contour:values"], [-0.13, 0.13, np.nan, -327.67, 327.67])
    assert decoded["contour:pos"][0] == 1.25
    for value in (-327.68, 327.68):
        values[0] = value
        head, decoded = unpack(pack(dict(layers=[layer]), arrays))
        assert "digits" not in head["arrays"][0]
        np.testing.assert_array_equal(decoded["contour:values"], values.astype("f4"))


def test_faces_are_the_readers_own_when_given():
    # stretched: cells 1, 2, 4 km between faces 0, 1, 3, 7; centres are their midpoints
    native = np.array([0.0, 1.0, 3.0, 7.0])
    centres = 0.5 * (native[1:] + native[:-1])
    np.testing.assert_array_equal(faces(centres, native), native)
    # without them, midpoints between centres: exact only on a uniform grid
    np.testing.assert_allclose(faces(np.array([0.5, 1.5, 2.5])), [0, 1, 2, 3])
    assert not np.allclose(faces(centres), native)


def test_window_finds_cells_from_the_centres_not_a_mean_spacing():
    # stretched centres: 1 km cells to x = 10, then 4 km cells
    x = np.concatenate([np.arange(0.5, 10, 1.0), 10 + np.arange(2.0, 40, 4.0)])
    i0, i1, j0, j1, s = window(x, x, (30.0, 40.0, 0.0, 5.0), 900)
    assert x[i0] < 30 and x[i1 - 1] > 40 and s == 1
    assert i0 >= 10  # (a mean spacing would start far to the west of x = 30)
    assert x[j0] <= 0.5 and x[j1 - 1] > 5
    assert window(x, x, None, 4)[4] == 5  # (20 cells at no more than 4 across)


def test_pack_round_trip_keeps_nan_and_order():
    a, b = np.array([[1.0, np.nan]]), np.array([3.0])
    head, arr = unpack(pack(dict(t=2), [("a", a), ("b", b)]))
    assert head["t"] == 2 and [x["name"] for x in head["arrays"]] == ["a", "b"]
    assert arr["a"][0, 0] == 1 and np.isnan(arr["a"][0, 1]) and arr["b"][0] == 3


def test_map_matches_fields_plane(client):
    run = client.get("/api/run").json()
    assert run["contour"] in ("w", "winterp") and run["nk"] == len(run["z"])
    head, arr = unpack(client.get("/api/map", params=dict(t=6, fk=5, ck=10)).content)
    fill, contour = head["layers"]
    assert (fill["field"], fill["k"], contour["k"]) == ("dbz", 5, 10)
    assert fill["palette"][0] == "#00000000"  # (clear below 5 dBZ, as v2)
    assert contour["levels"] == [5.0, 15.0, 25.0]  # (v2's default w contours)
    # label marks: each drawn level's first point in contour:pos, ascending, on a point
    marks = contour["marks"]["pos"]
    assert marks and marks[0][0] == 0 and {m[1] for m in marks} <= {5.0, 15.0, 25.0}
    assert all(np.isfinite(arr["contour:pos"][0, m[0]]) for m in marks)
    assert arr["fill:values"].shape == (run["nj"], run["ni"])
    np.testing.assert_allclose(arr["xc"], run["xh"], rtol=0, atol=1e-4)
    assert arr["xf"].size == run["ni"] + 1
    # the same values as v2's Fields.plane
    from atmo3d.registry import Registry
    _, F = Registry(DEMO, 1.0, 1).get()
    np.testing.assert_array_equal(arr["fill:values"], F.plane("dbz", 6, "level", 5))
    expected = F.plane(contour["field"], 6, "level", 10)
    np.testing.assert_allclose(arr["contour:values"], expected, atol=0.005, rtol=0)
    # a second ask is served from memory (v2's read count)
    again, _ = unpack(client.get("/api/map", params=dict(t=6, fk=5, ck=10)).content)
    assert again["server"]["cached"] and again["server"]["disk_reads"] == 0


def test_explore_expression_and_swath(client, tmp_path, monkeypatch):
    from atmo3d.core import swath
    from atmo3d.registry import Registry

    monkeypatch.setattr(swath, "CACHE_DIR", str(tmp_path))
    info = client.get("/api/run").json()
    run, fields = Registry(DEMO, 1., 1).get()
    params = dict(t=6, fill="dbz", fk=5, contour="")
    recipe = dict(expr="2 * dbz", units="dBZ")
    result = client.post("/api/map", params=params, json=recipe)
    assert result.status_code == 200, result.text
    head, arrays = unpack(result.content)
    layer = head["layers"][0]
    assert layer["units"] == "dBZ" and layer["analysis"] == recipe
    np.testing.assert_allclose(arrays["fill:values"], 2 * fields.plane("dbz", 6, "level", 5))
    assert client.get("/api/map", params=dict(params, fill=layer["field"])).status_code == 404

    window = dict(op="max", t0=info["times"][2], t1=info["times"][6], every=2)
    recipe["reduce"] = window
    expected, n = swath.reduce(run, fields, dict(field="dbz", mode="level", z=5, reduce=window), 6)
    assert n == 3
    for factor in (2, 3):
        recipe["expr"] = f"{factor} * dbz"
        result = client.post("/api/map", params=params, json=recipe)
        assert result.status_code == 200, result.text
        head, arrays = unpack(result.content)
        layer = head["layers"][0]
        assert layer["used"] == n
        np.testing.assert_allclose(arrays["fill:values"], factor * expected, rtol=1e-6)
    frame = dict(version=1, source=info["source"], t=6, time=info["times"][6],
                 box=info["extent"], analysis=recipe, fill=dict(field=layer["field"], k=5, lo=0, hi=200))
    response = client.post("/api/figure", json=frame)
    assert response.status_code == 200, response.text
    doc = response.json()
    assert doc["user_fields"][layer["field"]]["expr"] == recipe["expr"]
    assert next(iter(doc["layers"].values()))["reduce"] == window
    for bad in (dict(expr="().__class__"), dict(expr="missing_variable * 2"),
                dict(reduce=dict(window, every=0)), dict(reduce=dict(window, t0=-1)),
                dict(reduce=dict(window, op="composite")), dict(reduce=dict(window, t1=window["t0"]-1))):
        assert client.post("/api/map", params=params, json=bad).status_code == 422


def test_run_identity(client):
    run = client.get("/api/run").json()
    params = dict(t=1, source_id=run["source"], session="tab", rev=4)
    head, _ = unpack(client.get("/api/map", params=params).content)
    assert head["version"] == run["version"] == 1
    assert (head["source"], head["session"], head["rev"]) == (run["source"], "tab", 4)
    params["source_id"] = "previous"
    assert client.get("/api/map", params=params).status_code == 409


def test_map_window_and_errors(client):
    head, arr = unpack(client.get("/api/map", params=dict(
        t=1, view="-10,10,-5,5", maxpix=8)).content)
    w = head["window"]
    assert w["stride"] > 1 and arr["fill:values"].shape == (arr["yc"].size, arr["xc"].size)
    assert client.get("/api/map", params=dict(t=999)).status_code == 404
    assert client.get("/api/map", params=dict(t=0, fill="nope")).status_code == 404


def test_fill_only(client):
    head, arrays = unpack(client.get("/api/map?t=1&contour=").content)
    assert [layer["kind"] for layer in head["layers"]] == ["fill"]
    assert "contour:values" not in arrays
    # linked mode no longer needs a contour on map 1
    linked, _ = unpack(client.get("/api/map?t=1&contour=&mode=linked").content)
    assert [layer["kind"] for layer in linked["layers"]] == ["fill"]


def test_more_contours(client):
    w = client.get("/api/run").json()["contour"]
    more = [dict(field="dbz", k=3, levels="20, 40"), dict(field=w, k=2, levels="auto")]
    params = dict(t=6, fk=5, ck=10, levels="5, 15")
    head, arrays = unpack(client.get("/api/map", params=dict(params, contours=json.dumps(more))).content)
    fill, first, *rest = head["layers"]
    assert first["field"] == w and "array" not in first and first["levels"] == [5.0, 15.0]
    assert [(c["field"], c["k"], c["array"]) for c in rest] == [("dbz", 3, "contour1"), (w, 2, "contour2")]
    assert rest[0]["levels"] == [20.0, 40.0] and len(rest[1]["levels"]) > 0
    from atmo3d.registry import Registry
    _, F = Registry(DEMO, 1.0, 1).get()
    np.testing.assert_allclose(arrays["contour1:values"], F.plane("dbz", 6, "level", 3), atol=0.005, rtol=0)
    for tag in ("contour1", "contour2"):
        assert arrays[f"{tag}:pos"].shape[0] == 2 and f"{tag}:neg" in arrays
    # the first contour is today's reply
    single, single_arrays = unpack(client.get("/api/map", params=params).content)
    assert single["layers"][1] == first
    np.testing.assert_array_equal(single_arrays["contour:values"], arrays["contour:values"])
    for bad, words in ((json.dumps([dict(field="nope", k=0, levels="1")]), "Contour 2: no field"),
                       (json.dumps([dict(more[0], levels="5,,x")]), "Contour 2:"),
                       (json.dumps([dict(more[0], levels="0:1e9:1")]), "Contour 2:"),
                       (json.dumps(more * 3), "at most four"),
                       ("[{]", "at most four")):
        r = client.get("/api/map", params=dict(params, contours=bad))
        assert r.status_code == 422 and words in r.json()["detail"], (bad, r.text)
    r = client.get("/api/map", params=dict(params, levels="1:2:0"))
    assert r.status_code == 422 and "Contour 1:" in r.json()["detail"]
    assert client.get("/api/map", params=dict(params, contour="", contours=json.dumps(more))).status_code == 422


def test_map_transfer_to_figures(client, tmp_path):
    from atmo3d.figures import spec as fg

    info = client.get("/api/run").json()
    frame = dict(version=1, source=info["source"], t=6, time=info["times"][6],
                 box=[-10, 10, -5, 5], fill=dict(field=info["fill"], k=5, lo=0, hi=75),
                 contour=dict(field=info["contour"], k=10, levels=[-5, 5, 15]))
    response = client.post("/api/figure", json=frame)
    assert response.status_code == 200, response.text
    path = tmp_path / "map.json"
    path.write_bytes(response.content)
    doc = fg.load_spec(str(path))
    assert doc["version"] == 3 and len(doc["panels"]) == 1
    assert doc["runs"][0]["path"] == info["path"]
    assert doc["panels"][0]["time_s"] == frame["time"]
    assert doc["kinds"]["plan"]["domain"]["box"] == frame["box"]
    fill, contour = doc["layers"].values()
    assert (fill["mode"], fill["z"], fill["vmax"]) == ("level", 5, 75)
    assert contour["z"] == 10 and contour["levels"] == "-5.0, 5.0, 15.0"
    assert contour["lw"] == 1.125 and contour["clabel"] is False  # (an unstyled map: the Figures defaults)
    look = dict(color="#f472b6", lw=1.875, neg_dashed=False, clabel=True)
    styled = client.post("/api/figure", json=dict(frame, contour=dict(frame["contour"], **look)))
    assert styled.status_code == 200, styled.text
    path.write_bytes(styled.content)
    assert look.items() <= list(fg.load_spec(str(path))["layers"].values())[1].items()
    two = client.post("/api/figure", json=dict(frame, contours=[dict(field=info["fill"], k=5, levels=[30, 50], **look)]))
    assert two.status_code == 200, two.text
    path.write_bytes(two.content)
    _, *contours = fg.load_spec(str(path))["layers"].values()  # (the fill, then each contour)
    assert [c["levels"] for c in contours] == ["-5.0, 5.0, 15.0", "30.0, 50.0"] and look.items() <= contours[1].items()
    for bad in (dict(color="red"), dict(lw=0)):
        assert client.post("/api/figure", json=dict(frame, contour=dict(frame["contour"], **bad))).status_code == 422
    assert client.post("/api/figure", json=dict(frame, source="old")).status_code == 409
    for change in (dict(version=2), dict(time=-12345), dict(box=[1, 0, 0, 1])):
        assert client.post("/api/figure", json=dict(frame, **change)).status_code == 422


def test_wofs_member_map(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from synthetic_wofs import make_wofs
    from atmo3d.api import create_app
    from atmo3d.registry import Registry

    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    root = make_wofs(str(tmp_path / "exp" / "20220523"))
    path = os.path.join(root, "mem02")
    run, fields = Registry(path, 0.5, 1).get()
    with TestClient(create_app(path, 0.5, 1)) as client:
        info = client.get("/api/run").json()
        assert info["path"] == run.path and run.member == 2
        assert info["capabilities"]["terrain"] and info["contour"] == "W"
        head, arrays = unpack(client.get("/api/map?t=1&fk=1&ck=2").content)
        assert head["time_label"] == run.time_label(1)
        np.testing.assert_array_equal(arrays["fill:values"], fields.plane("REFL_10CM", 1, "level", 1))


def test_native_sweep_map(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import synthetic_radar
    from atmo3d.api import create_app
    from atmo3d.registry import Registry

    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    folder = str(tmp_path / "radar")
    synthetic_radar.write(folder)
    run, fields = Registry(folder, 0.5, 1).get()
    with TestClient(create_app(folder, 0.5, 1)) as client:
        info = client.get("/api/run").json()
        assert info["capabilities"]["native_polar"] and "z" not in info
        assert info["nk"] == 3
        head, arrays = unpack(client.get("/api/map?t=0&maxpix=80&contour=").content)
        layer, = head["layers"]
        assert layer["z"] is None and "0.5°" in layer["level_text"]
        later = unpack(client.get("/api/map?t=1&maxpix=80&contour=").content)[0]
        assert later["server"]["disk_reads"] > 0  # (output 0 was read on opening: first_echo)
        win = run.map_window(run.extent, 80)
        x, y, values = run.map_plane(fields, "reflectivity", 0, "sweep", 0, win)
        for key, expected in (("xc", x), ("yc", y), ("fill:values", values)):
            np.testing.assert_array_equal(arrays[key], expected.astype("f4"))
        assert client.get("/api/map?t=1&fk=2").status_code == 404
        assert client.get("/api/map?t=0&mode=scene").status_code == 200  # (test_radar_views.py: from the sweeps)
        frame = dict(version=1, source=info["source"], t=0, time=0, box=info["extent"],
                     fill=dict(field=info["fill"], k=0, lo=0, hi=75))
        refused = client.post("/api/figure", json=frame)  # (figures draw grids only)
        assert refused.status_code == 422 and "Regrid" in refused.text


@pytest.mark.parametrize("x,y", [([0, 1, 2], [0, 1, 2]), ([0, 1, 5], [0, 3, 4])])
def test_oblique_section(x, y):
    from types import SimpleNamespace
    from atmo3d.api.sections import section_points
    from atmo3d.core.render import sample_section

    run = SimpleNamespace(xh=x, yh=y, ni=3, nj=3, grid=True, terrain=False, z=[0, 1])
    distance, i, j = section_points(run, (0, y[-1], x[-1], 0))
    a = np.add.outer(np.multiply(y, 2.), x)
    samples = sample_section(run, np.stack([a, a + 1]), i, j, [0.5])
    u = distance / distance[-1]
    np.testing.assert_allclose(samples[0], x[-1] * u + 2 * y[-1] * (1 - u) + .5)


def test_dataset_access(client, monkeypatch):
    info = client.get("/api/run").json()
    monkeypatch.setattr("atmo3d.config.scan_runs", lambda: ([], True))
    listing = client.get("/api/datasets").json()
    assert listing["paths"] == [info["path"]]
    # (C6) metadata only for runs already open, keyed by path
    assert list(listing["metadata"]) == [info["path"]] and f"{info['nk']} levels" in listing["metadata"][info["path"]]
    assert client.get("/api/details", params={"folder": info["path"]}).json() | {"source": ""} == info | {"source": ""}
    params = dict(folder="/not-in-catalog", source_id=info["source"])
    assert client.get("/api/details", params=params).status_code == 404
    assert client.post("/api/refresh", params=params).status_code == 404
    assert client.get("/api/run", params=params).json()["path"] == info["path"]
    params["folder"] = info["path"]
    assert client.get("/api/settings", params=params).status_code == 403


def test_section_reply(client):
    x0, x1, y0, y1 = client.get("/api/run").json()["extent"]
    line = f"{x0},{y0},{x1},{y1}"
    head, arrays = unpack(client.get("/api/map", params=dict(t=6, line=line)).content)
    assert head["section"]["palette"]
    separate, parts = unpack(client.get("/api/map", params=dict(t=6, line=line, mode="section")).content)
    assert separate["layers"] == [] and separate["section"] == head["section"]
    assert "fill:values" not in parts and "contour:values" not in parts
    for name in ("distance", "heights", "section"):
        np.testing.assert_array_equal(parts[name], arrays[name])
    assert client.get("/api/map?t=6&mode=section").status_code == 422
    assert arrays["section"].shape == (len(arrays["heights"]), len(arrays["distance"]))
    assert client.get("/api/map?t=6&line=0,0,0,0").status_code == 422
    assert client.get("/api/map?t=6&mode=scene&sigma=-1").status_code == 422


def test_section_field_independent_of_contour(client):
    """An explicit section field samples without a contour and matches the old contour path."""
    info = client.get("/api/run").json()
    x0, x1, y0, y1 = info["extent"]
    line = f"{x0},{y1},{x1},{y0}"
    old, old_arrays = unpack(client.get("/api/map", params=dict(t=6, line=line, contour="dbz")).content)
    new, new_arrays = unpack(client.get("/api/map", params=dict(t=6, line=line, contour="", section="dbz")).content)
    assert [l["kind"] for l in new["layers"]] == ["fill"]  # (the map keeps its own layers)
    assert old["section"] == new["section"]
    assert (new["section"]["field"], new["section"]["units"]) == ("dbz", "dBZ")
    np.testing.assert_array_equal(old_arrays["section"], new_arrays["section"])
    other, arrays = unpack(client.get("/api/map", params=dict(t=6, line=line, contour="dbz",
                                                                section=info["contour"])).content)
    assert other["section"]["field"] == info["contour"] and other["section"]["units"] == "m/s"
    assert other["layers"][1]["field"] == "dbz"
    assert not np.array_equal(arrays["section"], new_arrays["section"], equal_nan=True)
    for params in (dict(section="missing"), dict(section="cref"), dict(section="dbz", line=""),
                   dict(contour="")):  # (legacy: no section field and no contour)
        params = dict(dict(t=6, line=line), **params)
        assert client.get("/api/map", params=params).status_code in (404, 422), params


def test_section_layers(client):
    """v2 xsec.py parity: extra fills, contours, in-plane wind, vertical limits, own range
    and a difference against another output; one request, layers on the section's grid."""
    import json
    info = client.get("/api/run").json()
    x0, x1, y0, y1 = info["extent"]
    line = f"{x0},{y0},{x1},{y1}"
    w = info["contour"]
    base, plain = unpack(client.get("/api/map", params=dict(t=6, line=line, section="dbz")).content)
    style = dict(bottom=1, top=8, low=0, high=60, fills=[dict(field=w, opacity=0.5)],
                 contours=[dict(field=w, levels="-5, 5")], vectors=dict(vector="wind", frame="ground", across=20))
    head, arrays = unpack(client.get("/api/map", params=dict(
        t=6, line=line, section="dbz", section_style=json.dumps(style))).content)
    s = head["section"]
    assert (s["bottom"], s["top"], s["lo"], s["hi"]) == (1, 8, 0, 60)
    shape = (len(arrays["heights"]), len(arrays["distance"]))
    assert arrays["section"].shape == arrays["section:fill0"].shape == shape
    assert s["fills"][0]["field"] == w and s["contours"][0]["levels"] == [-5, 5]
    assert arrays["section:contour0:pos"].shape[0] == 2 and arrays["section:contour0:neg"].shape[0] == 2
    assert arrays["vec:u"].shape == (arrays["vec:z"].size, arrays["vec:s"].size)
    assert s["vectors"]["units"] == "m/s"
    # same field at its own output: zero difference, symmetric range, diverging palette
    head, arrays = unpack(client.get("/api/map", params=dict(
        t=6, line=line, section="dbz", section_style=json.dumps(dict(minus=dict(t=6))))).content)
    finite = np.isfinite(arrays["section"])
    assert finite.any() and np.all(arrays["section"][finite] == 0)
    assert head["section"]["cmap"] == "RdBu_r" and head["section"]["difference"]
    assert base["section"]["field"] == head["section"]["field"] == "dbz"
    for bad in (dict(low=1), dict(bottom=5, top=2), dict(fills=[dict(field="cref")]),
                dict(minus=dict()), dict(minus=dict(source="nope")), dict(vectors=dict(vector="nope"))):
        r = client.get("/api/map", params=dict(t=6, line=line, section="dbz", section_style=json.dumps(bad)))
        assert r.status_code in (409, 422), bad
    assert client.get("/api/map", params=dict(t=6, section_style="{}")).status_code == 422


def test_section_mask(client):
    """The section field shows only where another field on the same transect passes; the range
    is worked out before masking, and missing mask values hide too."""
    import json
    info = client.get("/api/run").json()
    x0, x1, y0, y1 = info["extent"]
    line = f"{x0},{y0},{x1},{y1}"
    w = info["contour"]
    params = dict(t=6, line=line, section="dbz", mode="section")
    plain_head, plain = unpack(client.get("/api/map", params=params).content)
    _, mask_values = unpack(client.get("/api/map", params=dict(params, section=w)).content)
    mask = dict(field=w, op=">=", value=0.0)
    head, masked = unpack(client.get("/api/map", params=dict(
        params, section_style=json.dumps(dict(mask=mask)))).content)
    s = head["section"]
    assert s["mask"]["field"] == w and s["mask"]["op"] == ">="
    assert (s["lo"], s["hi"]) == (plain_head["section"]["lo"], plain_head["section"]["hi"])
    m = mask_values["section"]
    keep = np.isfinite(m) & (m >= 0)
    assert keep.any() and (~keep).any()
    np.testing.assert_array_equal(masked["section"][keep], plain["section"][keep])
    assert np.isnan(masked["section"][~keep]).all()
    for bad in (dict(field="nope", op=">", value=1), dict(field="cref", op=">", value=1),
                dict(field=w, op="==", value=1)):
        r = client.get("/api/map", params=dict(params, section_style=json.dumps(dict(mask=bad))))
        assert r.status_code == 422, bad


def test_section_fill_masks(client):
    """A further section fill's own mask: blank where it fails, same values and range elsewhere."""
    import json
    info = client.get("/api/run").json()
    x0, x1, y0, y1 = info["extent"]
    w = info["contour"]
    params = dict(t=6, line=f"{x0},{y0},{x1},{y1}", section="dbz", mode="section")
    def fills(**fill):
        style = dict(fills=[dict(field="dbz", opacity=0.5, **fill)])
        return unpack(client.get("/api/map", params=dict(params, section_style=json.dumps(style))).content)
    plain_head, plain = fills()
    _, mask_values = unpack(client.get("/api/map", params=dict(params, section=w)).content)
    head, masked = fills(mask=dict(field=w, op=">=", value=0.0))
    f, before = head["section"]["fills"][0], plain_head["section"]["fills"][0]
    assert f["mask"]["field"] == w and f["mask"]["op"] == ">=" and "mask" not in before
    assert (f["lo"], f["hi"]) == (before["lo"], before["hi"])
    assert "mask" not in head["section"]  # (the section field itself stays unmasked)
    np.testing.assert_array_equal(masked["section"], plain["section"])
    m = mask_values["section"]
    keep = np.isfinite(m) & (m >= 0)
    assert keep.any() and (~keep).any()
    np.testing.assert_array_equal(masked["section:fill0"][keep], plain["section:fill0"][keep])
    assert np.isnan(masked["section:fill0"][~keep]).all()
    for bad in (dict(field="nope", op=">", value=1), dict(field="cref", op=">", value=1),
                dict(field=w, op="==", value=1)):
        style = dict(fills=[dict(field="dbz", opacity=0.5, mask=bad)])
        r = client.get("/api/map", params=dict(params, section_style=json.dumps(style)))
        assert r.status_code == 422, bad


def test_fill_bounds(client):
    head, _ = unpack(client.get("/api/map?t=6&low=-2&high=8").content)
    assert (head["layers"][0]["lo"], head["layers"][0]["hi"]) == (-2, 8)
    for params in ("low=1", "low=3&high=2", "low=nan&high=3"):
        assert client.get("/api/map?t=6&" + params).status_code == 422


def test_explore_wind_and_palette(client):
    from atmo3d.core import vectors
    from atmo3d.registry import Registry

    info = client.get("/api/run").json()
    _, fields = Registry(DEMO, 1.0, 1).get()
    assert "ground" in info["wind_frames"] and "storm" not in info["wind_frames"]
    head, arrays = unpack(client.get("/api/map?t=6&wind=ground&wk=3&cmap=cividis").content)
    assert head["layers"][0]["cmap"] == "cividis"
    for key, expected in zip(("u", "v"), vectors.plane(fields, "wind", 6, "level", 3, "ground")):
        np.testing.assert_allclose(arrays[key], expected, rtol=1e-6)
    for invalid in ("wind=storm", "wind=ground&wk=-1", "cmap=unknown", "mode=scene&iso_field=cref"):
        assert client.get("/api/map?t=6&" + invalid).status_code == 422
    frame = dict(version=1, source=info["source"], t=6, time=info["times"][6],
                 box=[-10, 10, -5, 5], fill=dict(field=info["fill"], k=5, lo=0, hi=75),
                 overlays=[dict(field=info["contour"], k=2, lo=-5, hi=10, opacity=.4, cmap="plasma")],
                 wind=dict(frame="ground", style="barbs", k=3))
    response = client.post("/api/figure", json=frame)
    assert response.status_code == 200, response.text
    _, overlay, wind = response.json()["layers"].values()
    assert overlay["alpha"] == .4 and overlay["cmap"] == "plasma"
    assert wind["style"] == "barbs" and wind["z"] == info["z"][3]
    frame["wind"].update(style="arrows", ref=12.5)
    response = client.post("/api/figure", json=frame)
    assert response.status_code == 200, response.text
    _, _, arrows = response.json()["layers"].values()
    assert arrows["scale"] == vectors.FIG_SCALE * 12.5
    response = client.post("/api/figure", json=dict(frame, winds=[dict(frame="ground", style="arrows", k=1, color="#ffd166")]))
    assert response.status_code == 200, response.text
    _, _, _, second = response.json()["layers"].values()
    assert second["color"] == "#ffd166" and second["z"] == info["z"][1]


def test_performance_and_cache_clear(client):
    from fastapi.testclient import TestClient
    info = client.get("/api/run").json()
    client.get("/api/map", params=dict(t=6, line=",".join(map(str, [info["extent"][i] for i in (0, 2, 1, 3)])), section="dbz"))
    stats = client.get("/api/performance").json()
    assert stats["cache_budget_gb"] == 1.0 and stats["cpus"] >= 1
    assert stats["requests"] == 0  # (none in flight between requests)
    assert stats["cache_used_gb"] > 0 and stats["cached_fields"] > 0
    assert client.post("/api/cache/clear", params=dict(source_id=info["source"])).status_code == 403  # (not local)
    local = TestClient(client.app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"
    assert local.post("/api/cache/clear", params=dict(source_id="old")).status_code == 409
    cleared = local.post("/api/cache/clear", params=dict(source_id=info["source"])).json()
    assert cleared["cache_used_gb"] == 0 and cleared["cached_fields"] == 0


def test_map_layers_read_side_by_side(monkeypatch):
    """With readers free a map's planes are made together, then found kept by the layers."""
    from atmo3d.api import maps
    from atmo3d.core import pool
    from atmo3d.registry import Registry
    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    args = (6, "dbz", 5, "winterp", 10)
    options = dict(contours=[("winterp", 20, "auto")], wind="grid", wk=0)
    _, expected = maps.compute_map(*Registry(DEMO, 1.0, 1).get(), *args, **options)
    run, F = Registry(DEMO, 1.0, 2).get()
    maps.tm.time_reads(run)
    monkeypatch.setattr(pool, "spare", lambda: 2)
    made, make = [], F._make_plane
    monkeypatch.setattr(F, "_make_plane", lambda key, *a: made.append(key) or make(key, *a))
    head, arrays = maps.compute_map(run, F, *args, **options)
    assert len(made) == len(set(made)) == 5
    assert head["server"]["disk_reads"] == 5
    for (name, a), (other, b) in zip(arrays, expected, strict=True):
        assert name == other
        np.testing.assert_array_equal(a, b)


def test_map_contours_and_arrows_made_beside(monkeypatch):
    """With two readers a map's contour lines and arrow planes are made on the layer
    threads, and the map is the one made inline with a single reader."""
    import threading
    from atmo3d.api import maps
    from atmo3d.registry import Registry
    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    args = (6, "dbz", 5, "winterp", 10)
    options = dict(contours=[("winterp", 20, "auto"), ("dbz", 2, "auto")], wind="grid", wk=0,
                   winds=[maps.Wind(frame="grid", k=8)])
    expected_head, expected = maps.compute_map(*Registry(DEMO, 1.0, 1).get(), *args, **options)
    where, lines = [], maps.contour_lines
    monkeypatch.setattr(maps, "contour_lines",
                        lambda *a: where.append(threading.current_thread().name) or lines(*a))
    head, arrays = maps.compute_map(*Registry(DEMO, 1.0, 2).get(), *args, **options)
    assert len(where) == 6 and all(n.startswith("atmo3d-layers") for n in where)
    assert [l.get("marks") for l in head["layers"]] == [l.get("marks") for l in expected_head["layers"]]
    for (name, a), (other, b) in zip(arrays, expected, strict=True):
        assert name == other
        np.testing.assert_array_equal(a, b)
