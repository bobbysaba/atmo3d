"""Map layers in the v3 service: an overlay's own mask (api/masks.py) and field aliases."""
import json
import os

import numpy as np
import pytest

pytest.importorskip("fastapi")

DEMO = os.path.join(os.path.dirname(__file__), "..", "..", "demo_data", "supercell")


def unpack(b):  # (as test_api.unpack: header length, JSON header, word-aligned arrays)
    import struct
    n = struct.unpack("<I", b[:4])[0]
    head = json.loads(b[4:4 + n])
    arrays = {}
    for item in head["arrays"]:
        dtype = "<i2" if "digits" in item else "<f4"
        data = np.frombuffer(b, dtype, int(np.prod(item["shape"])), 4 + n + 4 * item["offset"])
        if "digits" in item:
            data = np.where(data == -32768, np.nan, data / 10**item["digits"])
        arrays[item["name"]] = data.reshape(item["shape"])
    return head, arrays


@pytest.fixture(scope="module")
def demo():
    from fastapi.testclient import TestClient
    from atmo3d.api import create_app
    from atmo3d.registry import Registry
    run, fields = Registry(DEMO, 1.0, 1).get()
    return TestClient(create_app(DEMO, 1.0, 1)), run, fields


def test_mask_hides_failing_and_missing_cells_without_changing_the_range(demo):
    client, run, F = demo
    info = client.get("/api/run").json()
    fill, w = info["fill"], info["contour"] or info["fill"]
    params = dict(t=0, fill=fill, fk=2, contour="", maxpix=60)
    plain_head, plain = unpack(client.get("/api/map", params=params).raise_for_status().content)
    mask = dict(field=w, k=3, op=">=", value=0.0)
    response = client.get("/api/map", params=dict(params, mask=json.dumps(mask)))
    head, masked = unpack(response.raise_for_status().content)
    layer, = head["layers"]
    assert layer["mask"]["field"] == w and layer["mask"]["op"] == ">="
    assert (layer["lo"], layer["hi"]) == (plain_head["layers"][0]["lo"], plain_head["layers"][0]["hi"])
    win = head["window"]
    m = F.plane(w, 0, "level", 3)[win["j0"]:win["j1"]:win["stride"], win["i0"]:win["i1"]:win["stride"]]
    keep = np.isfinite(m) & (m >= 0)
    a, b = plain["fill:values"], masked["fill:values"]
    np.testing.assert_array_equal(b[keep], a[keep])
    assert np.isnan(b[~keep]).all()


@pytest.mark.parametrize("mask", [dict(field="nope", k=0, op=">", value=1),
                                  dict(field="dbz", k=0, op="==", value=1),
                                  dict(field="dbz", k=9999, op=">", value=1),
                                  dict(field="dbz", k=0, op=">", value=1, extra=1)])
def test_invalid_masks_are_rejected(demo, mask):
    client, run, F = demo
    if "dbz" not in F:
        pytest.skip("demo has no dbz")
    response = client.get("/api/map", params=dict(t=0, maxpix=40, mask=json.dumps(mask)))
    assert response.status_code == 422
    assert response.json()["detail"].startswith("Invalid mask:")


def test_aliases_come_from_the_readers_roles(demo):
    client, run, F = demo
    fields = {f["name"]: f for f in client.get("/api/run").json()["fields"]}
    name = F.role("w")
    if name is None or name not in fields:
        pytest.skip("no vertical velocity role")
    assert "vertical velocity" in fields[name]["aliases"]
    assert all(a.lower() != n.lower() for n, f in fields.items() for a in f.get("aliases", []))


def test_mask_sweep_must_exist_on_radar():
    """On sweeps the mask's k is a sweep index, checked against the volume."""
    from types import SimpleNamespace
    from atmo3d.api.masks import FillMask
    run = SimpleNamespace(grid=False, nsweeps=3)
    F = {"dbz": SimpleNamespace(ndim=2)}
    FillMask(field="dbz", k=2, op=">=", value=30).check(run, F)
    with pytest.raises(ValueError, match="sweep 3"):
        FillMask(field="dbz", k=3, op=">=", value=30).check(run, F)


def test_surface_masks(demo):
    client, run, F = demo
    w = F.role("w")
    flat = next((n for n, d in F.defs.items() if d.ndim == 2), None)
    if w is None or flat is None:
        pytest.skip("demo has no w or 2D field")
    t = len(run.times) - 1
    plain = dict(t=t, mode="scene", iso_field=w, iso=5, sigma=0)
    _, base = unpack(client.get("/api/map", params=plain).content)
    if "faces" not in base:
        pytest.skip("no w = 5 m/s surface at the last output")
    def masked(field, op, value):
        mask = json.dumps(dict(field=field, k=0, op=op, value=value))
        r = client.get("/api/map", params=dict(plain, mask=mask))
        assert r.status_code == 200, r.text
        return unpack(r.content)[1]
    every = masked(w, ">", -1e9)  # (passes everywhere: the same surface)
    np.testing.assert_array_equal(every["faces"], base["faces"])
    np.testing.assert_array_equal(every["xyz"], base["xyz"])
    assert "faces" not in masked(w, ">", 1e9)  # (fails everywhere: none)
    some = masked(flat, ">=", float(np.nanmedian(F.plane(flat, t, "level", 0))))  # (2D: whole columns)
    assert "faces" not in some or len(some["faces"]) <= len(base["faces"])
