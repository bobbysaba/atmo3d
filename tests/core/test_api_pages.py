"""Pages (browser tabs) of one v3 service, and comparisons across grids."""
import os

import numpy as np
import pytest

from atmo3d.core import render
from api_demo import DEMO, unpack


@pytest.fixture
def local():
    from fastapi.testclient import TestClient
    from atmo3d.api import create_app
    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    c = TestClient(create_app(DEMO, 1.0, 1), base_url="http://localhost", client=("127.0.0.1", 5007))
    c.headers["sec-fetch-site"] = "same-origin"
    return c


def test_pages_do_not_disturb_each_other(local):
    a, b = (local.get("/api/run").json() for _ in range(2))
    assert a["source"] != b["source"] and dict(a, source="") == dict(b, source="")

    def compare(page):
        return local.post("/api/reference", params=dict(folder=page["path"], source_id=page["source"]))

    def change(page):
        return local.get("/api/map", params=dict(t=7, contour="", source_id=page["source"],
                                                 reference_id=page["source"], reference_t=6)).status_code

    assert compare(a).is_success and change(a) == 200 and change(b) == 409
    new = local.post("/api/refresh", params=dict(source_id=b["source"])).json()
    assert change(a) == 200  # (b's Refresh ended nothing of a's)
    for path in ("/api/refresh", "/api/cache/clear"):
        assert local.post(path, params=dict(source_id=b["source"])).status_code == 409
    again = local.get("/api/run", params=dict(source_id=a["source"])).json()  # (a browser reload)
    assert again["path"] == a["path"] and again["source"] not in (a["source"], new["source"])
    for _ in range(20):
        assert change(a) == 200  # (in use: kept)
        local.get("/api/run")
    assert change(new) == 409  # (idle, and many pages since)


def test_comparison_with_another_grid(local, tmp_path, monkeypatch):
    """The run against itself on every other column and level: a difference near 0 inside."""
    from netCDF4 import Dataset
    coarse = tmp_path / "coarse"
    coarse.mkdir()
    text = open(os.path.join(DEMO, "namelist.input"), encoding="utf-8").read()
    (coarse / "namelist.input").write_text(text)
    with Dataset(os.path.join(DEMO, "cm1out_000007.nc")) as src, \
            Dataset(coarse / "cm1out_000001.nc", "w") as out:
        step = {}
        for n, d in src.dimensions.items():
            step[n] = slice(None, None, 2) if len(d) > 4 else slice(None)
            out.createDimension(n, None if d.isunlimited() else len(range(len(d))[step[n]]))
        out.setncatts({k: src.getncattr(k) for k in src.ncattrs()})
        for n, v in src.variables.items():
            w = out.createVariable(n, v.dtype, v.dimensions)
            w.setncatts({k: v.getncattr(k) for k in v.ncattrs() if k != "_FillValue"})
            w[:] = v[tuple(step[d] for d in v.dimensions)]
    monkeypatch.setattr("atmo3d.config.scan_runs", lambda: ([str(coarse)], True))
    local.get("/api/datasets")
    run = local.get("/api/run").json()
    other = local.post("/api/reference", params=dict(folder=str(coarse), source_id=run["source"])).json()
    assert other["interpolated"] and other["ni"] < run["ni"] and other["nk"] < run["nk"], other
    fine = local.get("/api/map", params=dict(t=6, fill="thpert", fk=6, contour="", source_id=run["source"]))
    r = local.get("/api/map", params=dict(t=6, fill="thpert", fk=6, contour="", source_id=run["source"],
                                          reference_id=other["source"], reference_t=0))
    assert r.status_code == 200, r.text
    head, d = unpack(r.content)
    assert "interpolated" in head["layers"][0]["label"]
    a, d = unpack(fine.content)[1]["fill:values"], d["fill:values"]
    ok = np.isfinite(d)
    assert ok.mean() > 0.9 and np.abs(d[ok]).mean() < 0.35 * np.nanstd(a)
    plot = dict(source=run["source"], reference_id=other["source"], field="thpert", level=6, start=6,
                box=[-5, 5, -5, 5], statistic="mean", threshold=0, percent=False, reference_t=0)
    r = local.post("/api/reference/series", json=plot)
    assert r.status_code == 422 and "matching grids" in r.text
    assert local.post("/api/ensemble", params=dict(source_id=run["source"]),
                      json=[str(coarse)]).status_code == 422


def test_a_model_level_is_compared_at_its_height():
    from types import SimpleNamespace as NS

    class Flds(dict):
        def __init__(self, z):
            super().__init__(f=NS(ndim=3, label="f"), s=NS(ndim=2, label="s"))
            self.run = NS(xh=np.arange(4.), yh=np.arange(3.), z=np.asarray(z), name="r")

        def plane(self, name, t, mode, level, storm=None):
            return mode, level

    a, b = Flds([.5, 1.5, 2.5]), Flds([1., 2., 3.])
    assert render.minus_plane(a, b, "f", 0, "level", 1) == ("height", 1.5)
    assert render.minus_plane(a, a, "f", 0, "level", 1) == ("level", 1)
    assert render.minus_plane(a, b, "s", 0, "level", 1) == ("level", 1)


def test_opens_at_the_first_echo(local):
    from types import SimpleNamespace as NS
    from atmo3d.api.service import first_echo
    read = []

    def plane(name, t, *at):
        read.append(t)
        return np.array([[np.nan, 45. if t >= 37 else 0.]])

    run = NS(z=[.5, 1.], times=range(100), grid=True, nk=2)
    assert first_echo(run, NS(plane=plane), "dbz") == 37 and len(read) < 10
    assert first_echo(run, NS(plane=lambda *a: np.zeros((1, 1))), "dbz") == 0
    assert first_echo(run, None, None) == 0
    assert local.get("/api/run").json()["start"] > 0


def test_bench_plays_the_v3_requests(tmp_path):
    import json
    import subprocess
    import sys
    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    out = tmp_path / "out.json"
    done = subprocess.run([sys.executable, "-m", "atmo3d", "bench", DEMO, "--steps", "1", "--workers", "1",
                           "--cache-gb", "1", "--out", str(out)], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    rows = json.loads(out.read_text())["rows"]
    assert len(rows) > 10 and not [r for r in rows if "error" in r], done.stdout


def test_a_new_build_shows_at_once(local):
    page = local.get("/")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-cache"
    again = local.get("/", headers={"if-none-match": page.headers["etag"]})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"
