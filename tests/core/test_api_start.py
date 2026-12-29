"""v3 startup: the welcome browser without a dataset, the launcher's messages, atmo3d
doctor and the offline geographic context (api/geography.py)."""
import os

import numpy as np
import pytest

pytest.importorskip("fastapi")

DEMO = os.path.join(os.path.dirname(__file__), "..", "..", "demo_data", "supercell")


@pytest.fixture
def welcome(monkeypatch):
    from fastapi.testclient import TestClient
    from atmo3d.api import create_app
    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    monkeypatch.setattr("atmo3d.config.scan_runs", lambda: ([os.path.abspath(DEMO)], True))
    return TestClient(create_app(None, 0.5, 1))


def test_welcome_answers_only_browser_routes(welcome):
    reply = welcome.get("/api/run")
    assert reply.status_code == 409 and reply.json()["welcome"]
    for route in ("/api/map?t=0", "/api/performance", "/api/geo?source_id=x"):
        assert welcome.get(route).status_code == 409
    assert welcome.get("/api/ping").status_code == 200
    listing = welcome.get("/api/datasets").json()
    assert listing["paths"] == [os.path.abspath(DEMO)]
    assert listing["types"][os.path.abspath(DEMO)]


def test_welcome_opens_a_discovered_dataset_once(welcome):
    assert welcome.post("/api/open?folder=/not/listed").status_code == 403  # (not local)
    welcome.get("/api/datasets")
    info = welcome.post("/api/open", params=dict(folder=os.path.abspath(DEMO))).json()
    assert welcome.get("/api/run").json()["path"] == info["path"]
    assert welcome.post("/api/open", params=dict(folder=os.path.abspath(DEMO))).status_code == 409
    assert welcome.get("/api/map?t=0&maxpix=40").status_code == 200


def test_a_typed_folder_is_searched(tmp_path, monkeypatch):
    import synthetic_radar
    from fastapi.testclient import TestClient
    from atmo3d import config
    from atmo3d.api import create_app
    scan = config.scan_runs
    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    monkeypatch.setattr("atmo3d.config.scan_runs", lambda roots=None: scan(roots) if roots else ([], True))
    run = str(tmp_path / "data" / "KTLX")
    synthetic_radar.write(run)
    (tmp_path / "empty").mkdir()
    app = create_app(None, 0.5, 1)
    assert TestClient(app).post("/api/find", params=dict(folder=str(tmp_path))).status_code == 403  # (not local)
    local = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5007))
    local.headers["sec-fetch-site"] = "same-origin"

    def find(folder):
        return local.post("/api/find", params=dict(folder=str(folder)))

    got = find(f"{tmp_path}/").json()
    assert got == dict(folder=str(tmp_path), paths=[run], complete=True, types={run: "radar"})
    assert find(run).json()["paths"] == [run]
    assert find(tmp_path / "empty").json()["paths"] == []
    assert find(tmp_path / "missing").status_code == 404
    assert find("/").status_code == 422  # (a shared folder)
    assert local.get("/api/datasets").json()["paths"] == [run]  # (a rescan keeps it)
    assert local.post("/api/open", params=dict(folder=run)).status_code == 200


def test_cm1_has_no_geography_and_says_why(welcome):
    welcome.get("/api/datasets")
    info = welcome.post("/api/open", params=dict(folder=os.path.abspath(DEMO))).json()
    geo = welcome.get("/api/geo", params=dict(source_id=info["source"])).json()
    assert geo["supported"] is False and "no map projection" in geo["reason"]
    assert geo["layers"] and not any(layer["available"] for layer in geo["layers"])
    assert welcome.get("/api/geo", params=dict(source_id="old")).status_code == 409


def test_wofs_lines_lie_on_the_grid(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from synthetic_wofs import make_wofs
    from atmo3d.api import create_app
    from atmo3d.registry import Registry

    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    path = os.path.join(make_wofs(str(tmp_path / "exp" / "20220523")), "mem02")
    run, _ = Registry(path, 0.5, 1).get()
    with TestClient(create_app(path, 0.5, 1)) as client:
        source = client.get("/api/run").json()["source"]
        geo = client.get("/api/geo", params=dict(source_id=source)).json()
    assert geo["supported"]
    kinds = {layer["kind"]: layer for layer in geo["layers"]}
    assert not kinds["roads"]["available"] and not kinds["places"]["available"]
    assert not kinds["radar"]["available"] and "radar dataset" in kinds["radar"]["reason"]
    assert kinds["lakes"]["water"]
    x, y = run.geo.lines("states")
    got = geo["lines"]["states"]
    assert len(got["x"]) == len(x)
    finite = np.isfinite(x)
    np.testing.assert_allclose(np.array(got["x"], float)[finite], x[finite], atol=1e-3)
    # the hover table returns the projection's own lat/lon at the grid's centre
    t = geo["lonlat"]
    lon, lat = run.geo.lonlat(0.5 * (t["x0"] + t["x1"]), 0.5 * (t["y0"] + t["y1"]))
    c = (t["n"] // 2) * t["n"] + t["n"] // 2
    assert abs(t["lon"][c] - float(lon)) < 1e-4 and abs(t["lat"][c] - float(lat)) < 1e-4


def test_radar_site_and_rings(tmp_path, monkeypatch):
    import synthetic_radar
    from atmo3d.api import geography
    from atmo3d.registry import Registry

    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    folder = str(tmp_path / "radar")
    synthetic_radar.write(folder)
    run, _ = Registry(folder, 0.5, 1).get()
    geo = geography.describe(run)
    if run.geo is None:
        assert not geo["supported"]
        return
    site = geo["radar"]
    assert abs(site["x"]) < 1e-6 and abs(site["y"]) < 1e-6  # (sweeps are centred on the radar)
    assert site["rings"] == [50.0 * k for k in range(1, int(np.max(run.ranges) // 50) + 1)]


def test_access_lines(monkeypatch):
    from atmo3d.__main__ import access_lines
    for name in ("PBS_JOBID", "SLURM_JOB_ID", "JUPYTERHUB_SERVICE_PREFIX", "SSH_CONNECTION"):
        monkeypatch.delenv(name, raising=False)
    assert access_lines(5009) == ["  This machine:  http://localhost:5009/"]
    monkeypatch.setenv("SSH_CONNECTION", "1 2 3 4")
    assert any("ssh -N -L 5009:localhost:5009" in line for line in access_lines(5009))
    monkeypatch.setenv("PBS_JOBID", "1.casper")
    assert any(" -J " in line for line in access_lines(5009))


def test_atmo3d_starts_the_app(monkeypatch, demo_run):
    """Plain `atmo3d RUN` serves the app, on the port setting unless --port says otherwise."""
    import uvicorn
    from atmo3d import __main__ as cli
    from atmo3d.core import pool
    asked, served = [], []
    monkeypatch.setattr(pool, "warm", lambda n: None)
    monkeypatch.setattr(pool, "close", lambda: None)
    monkeypatch.setattr(cli, "_free_port", lambda port, address: asked.append(port) or port)
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: served.append(kw["port"]))
    assert cli.main([demo_run, "--workers", "1", "--cache-gb", "0.5"]) == 0
    assert cli.main([demo_run, "--workers", "1", "--cache-gb", "0.5", "--port", "5123"]) == 0
    assert asked == served == [5006, 5123]
    with pytest.raises(SystemExit, match="no folder"):
        cli.main(["/no/such/run"])


def test_help_lists_the_commands(capsys):
    from atmo3d.__main__ import main
    with pytest.raises(SystemExit) as done:
        main(["--help"])
    text = capsys.readouterr().out
    assert done.value.code == 0
    assert all(w in text for w in ("--port", "atmo3d render", "atmo3d export", "atmo3d bench", "atmo3d doctor"))


def test_doctor_reports_each_check(monkeypatch):
    from atmo3d import doctor
    results = doctor.checks(port=0)
    names = {name for _, name, _ in results}
    assert {"Python", "numpy", "fastapi", "Browser interface", "Settings", "Resources", "Port"} <= names
    assert all(status in ("ok", "warn", "fail") for status, _, _ in results)
