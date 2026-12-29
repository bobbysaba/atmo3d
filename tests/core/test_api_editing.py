"""Explore's editors: your fields from the field browser, the settings form, parcel export."""
import os

import numpy as np
import pytest

pytest.importorskip("fastapi")

DEMO = os.path.join(os.path.dirname(__file__), "..", "..", "demo_data", "supercell")


@pytest.fixture(scope="module")
def app():
    from atmo3d.api import create_app
    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    return create_app(DEMO, 1.0, 1)


@pytest.fixture
def local(app):
    from fastapi.testclient import TestClient
    c = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5007))
    c.headers["sec-fetch-site"] = "same-origin"
    return c


@pytest.fixture
def fields_file(tmp_path, monkeypatch):
    from atmo3d.core import userfields as U
    p = tmp_path / "fields.toml"
    p.write_text('# mine\n[fields.twice_w]\nexpr = "2 * w"\nunits = "m/s"\n', encoding="utf-8")
    monkeypatch.setenv("ATMO3D_FIELDS_FILE", str(p))
    U.reset()
    U.reload()
    yield p
    monkeypatch.delenv("ATMO3D_FIELDS_FILE")
    U.reset()
    U.reload()


def names(reply):
    return {f["name"]: f for f in reply["fields"]}


def test_user_fields_from_the_browser(app, local, fields_file):
    from fastapi.testclient import TestClient
    edit = dict(name="grw", label="Ground-relative speed", units="m/s",
                expr="hypot(u + umove, v + vmove)")
    assert TestClient(app).post("/api/user-fields", json=dict(edit, action="save")).status_code == 403
    ok = local.post("/api/user-fields", json=dict(edit, action="check")).json()
    assert ok == dict(ok=True, kind="3D field")
    bad = local.post("/api/user-fields", json=dict(edit, action="check", expr="nosuch * 2")).json()
    assert not bad["ok"] and "nosuch" in bad["why"]
    assert local.post("/api/user-fields", json=dict(edit, action="save", expr="nosuch")).status_code == 422
    assert local.post("/api/user-fields", json=dict(edit, action="save", name="twice_w")).status_code == 422

    reply = local.post("/api/user-fields", json=dict(edit, action="save"))
    assert reply.status_code == 200, reply.text
    got = names(reply.json())
    assert got["grw"]["user"] == dict(expr=edit["expr"], label=edit["label"], editable=True)
    assert "twice_w" in got and "grw" in names(local.get("/api/run").json())
    assert (fields_file.parent / "fields.toml.bak").read_text(encoding="utf-8").startswith("# mine")
    text = fields_file.read_text(encoding="utf-8")
    assert '[fields.twice_w]\nunits = "m/s"\nexpr = "2 * w"' in text and "[fields.grw]" in text

    m = local.get("/api/map", params=dict(t=3, fill="grw", fk=2, contour="", ck=0, levels=""))
    assert m.status_code == 200, m.text

    renamed = local.post("/api/user-fields", json=dict(edit, action="save", name="grw2",
                                                       previous="grw", units="kt")).json()
    got = names(renamed)
    assert "grw" not in got and got["grw2"]["units"] == "kt"
    gone = local.post("/api/user-fields", json=dict(action="delete", name="grw2")).json()
    assert "grw2" not in names(gone) and "twice_w" in names(gone)
    assert local.post("/api/user-fields", json=dict(action="delete", name="grw2")).status_code == 422


def test_a_broken_entry_blocks_rewrites_but_can_be_deleted(local, fields_file):
    from atmo3d.core import userfields as U
    fields_file.write_text(fields_file.read_text(encoding="utf-8")
                           + '\n[fields.broken]\nexpr = "w"\nshade = 3\n', encoding="utf-8")
    U.reload()
    info = local.get("/api/run").json()
    new = dict(action="save", name="fine", expr="w * 3")
    assert "broken" in local.post("/api/user-fields", json=new).json()["detail"]
    assert local.post("/api/user-fields", json=dict(action="delete", name="broken")).status_code == 200
    assert local.post("/api/user-fields", json=new).status_code == 200


def test_settings_form(app, local, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from atmo3d import config
    path = tmp_path / "config.toml"
    monkeypatch.setitem(config._state, "path", str(path))
    config.load()
    try:
        assert TestClient(app).get("/api/config").status_code == 403
        form = local.get("/api/config").json()
        keys = {k["name"]: k for k in form["keys"]}
        assert form["path"] == str(path) and not form["exists"]
        assert keys["port"]["value"] == 5006 and keys["maxpix"]["value"] == 900
        refused = local.post("/api/config", json=dict(values=dict(runs_root=[str(tmp_path / "none")])))
        assert refused.status_code == 422 and "Not a folder" in refused.json()["detail"]
        assert not path.exists()
        assert local.post("/api/config", json=dict(values=dict(nope=1))).status_code == 422
        saved = local.post("/api/config", json=dict(values=dict(
            runs_root=[str(tmp_path)], maxpix="1200", show_hidden_fields=True)))
        assert saved.status_code == 200, saved.text
        assert config.get("maxpix") == 1200 and config.get("show_hidden_fields") is True
        assert config.get("runs_root") == [str(tmp_path)] and path.exists()
    finally:
        monkeypatch.undo()
        config.load()


def test_parcel_export(local, tmp_path, monkeypatch):
    import netCDF4
    from atmo3d.core.services import parcels
    from atmo3d.registry import Registry

    monkeypatch.setenv("ATMO3D_EXPORTS_DIR", str(tmp_path))
    info = local.get("/api/run").json()
    run, fields = Registry(DEMO, 1.0, 1).get()
    pf = parcels.for_run(run, fields)
    ids = [0, 3, 7]
    body = dict(source=info["source"], ids=ids, name="my set", format="nc")
    reply = local.post("/api/parcels/export", json=body)
    assert reply.status_code == 200, reply.text
    out = reply.json()
    assert out["parcels"] == 3 and out["times"] == pf.nt and out["path"].startswith(str(tmp_path))
    with netCDF4.Dataset(out["path"]) as d:
        np.testing.assert_allclose(d["x"][:], pf.read("x", ids), rtol=1e-6)
    again = local.post("/api/parcels/export", json=body)
    assert again.status_code == 409 and again.json()["detail"]["exists"] == out["path"]
    assert local.post("/api/parcels/export", json=dict(body, overwrite=True)).status_code == 200

    until = float(run.times[4])
    csv = local.post("/api/parcels/export", json=dict(body, format="csv", until=until, every=2,
                                                       variables=["w"])).json()
    last = pf.index_before(until, tol=0)
    assert csv["times"] == len(range(0, last + 1, 2))
    lines = [l for l in open(csv["path"], encoding="utf-8") if not l.startswith("#")]
    assert lines[0].strip().split(",")[:6] == ["parcel", "time_s", "x_km", "y_km", "z_km", "w"]
    assert local.post("/api/parcels/export", json=dict(body, variables=["nosuch"])).status_code == 422
    assert local.post("/api/parcels/export", json=dict(body, source="old")).status_code == 409


def test_parcel_set_saved_to_disk(local, tmp_path, monkeypatch):
    """Figures and atmo3d export --parcels list the sets on disk (list_sets)."""
    from atmo3d.core.services import parcels
    from atmo3d.registry import Registry

    monkeypatch.setenv("ATMO3D_EXPORTS_DIR", str(tmp_path))
    run, _ = Registry(DEMO, 1.0, 1).get()
    body = dict(source=local.get("/api/run").json()["source"], ids=[7, 0, 3], name="my set")
    reply = local.post("/api/parcels/save", json=body)
    assert reply.status_code == 200, reply.text
    path = reply.json()["path"]
    assert path.startswith(str(tmp_path)) and parcels.list_sets(run.path) == [path]
    assert parcels.ParcelSet.load(path).ids.tolist() == [0, 3, 7]
    other = dict(body, ids=[1])
    again = local.post("/api/parcels/save", json=other)
    assert again.status_code == 409 and again.json()["detail"]["exists"] == path
    assert parcels.ParcelSet.load(path).ids.tolist() == [0, 3, 7]
    assert local.post("/api/parcels/save", json=dict(other, overwrite=True)).status_code == 200
    assert parcels.ParcelSet.load(path).ids.tolist() == [1]
    assert local.post("/api/parcels/save", json=dict(body, ids=[-1])).status_code == 422
