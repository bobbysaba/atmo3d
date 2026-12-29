"""The radar's tool and AWS source in the browser app (atmo3d_radar.tool, core.tools),
without the network."""

import pytest

from test_radar_live import S, T, archive  # noqa: E402

from atmo3d_radar import aws, live, regrid  # noqa: E402

LOCAL = {"sec-fetch-site": "same-origin"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from atmo3d import config
    from atmo3d.api import create_app
    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    monkeypatch.setattr(config, "save", lambda values: None)
    folder = tmp_path / "KTLX_20130520"
    folder.mkdir()
    S.write(str(folder), T[:1])
    with TestClient(create_app(str(folder), 0.5, 1), base_url="http://localhost",
                    client=("127.0.0.1", 1)) as c:
        c.info = c.get("/api/run").json()
        yield c


def ask(client, **kw):
    r = client.post("/api/tool", headers=LOCAL, json=dict(
        dict(key="sweeps", source=client.info["source"], t=0, field="reflectivity"), **kw))
    return r.status_code, r.json()


def test_sweeps_gate_and_column(client):
    assert [t["key"] for t in client.info["tools"]] == ["sweeps", "vad"]
    code, got = ask(client, level=1)
    assert code == 200, got
    table = next(b for b in got["blocks"] if "table" in b)
    assert table["picked"] == 1 and len(table["table"]) == len(table["levels"]) == client.info["nk"]
    x = client.info["extent"][1] / 2
    _, got = ask(client, level=1, x=x, y=x / 2)
    rows = dict(next(b for b in got["blocks"] if "rows" in b)["rows"])
    assert float(rows["Ground distance"].split()[0]) == pytest.approx(1.25 ** 0.5 * x, abs=0.5)
    plot = next(b for b in got["blocks"] if "line" in b)
    assert len(plot["line"][0]) == len(plot["line"][1]) > 5 and plot["points"][2]
    assert ask(client, x=1.0)[0] == 422
    assert ask(client, key="none")[0] == 404


def test_regrid_and_back(client):
    code, got = ask(client, action="regrid", values=dict(dx=5, dz=1, range=50))
    assert code == 200, got
    assert regrid.parse(got["open"])[1].dx == 5
    assert ask(client, action="regrid", values=dict(dx=0))[0] == 422
    assert client.post("/api/tool", json=dict(  # (another site's page)
        key="sweeps", source=client.info["source"], t=0, action="regrid")).status_code == 403
    r = client.post("/api/refresh", params=dict(source_id=client.info["source"], folder=got["open"]))
    assert r.status_code == 200, r.text
    native, client.info = client.info, r.json()
    assert client.info["capabilities"]["grid"] and client.info["times"] == native["times"]
    assert client.get("/api/map?t=0&fk=1").status_code == 200
    assert ask(client, action="native")[1]["open"] == native["path"]


def test_aws_source(client, archive, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(aws, "default_root", lambda: str(tmp_path / "got"))
    assert [s["key"] for s in client.get("/api/datasets").json()["sources"]] == ["nexrad"]

    def post(action="", **values):
        r = client.post("/api/source", headers=LOCAL,
                        json=dict(key="nexrad", action=action, values=values))
        return r.status_code, r.json()

    window = {"site": "ktlx", "day": "2013-05-20", "from": "19:30", "to": "20:30"}
    form = next(b for b in post(**window)[1]["blocks"] if b.get("form"))
    assert form["form"][0]["value"] == "ktlx"
    assert "2 volumes" in post("find", **window)[1]["message"]
    code, got = post("fetch", **window)
    assert code == 200 and (got["done"], got["total"]) == (1, 2)
    code, got = post("fetch", **window, **got["next"])
    assert code == 200 and got["open"].endswith("KTLX_20130520") and not got["follow"]
    assert client.get("/api/details", params=dict(folder=got["open"])).json()["model"] == "radar"
    assert post("fetch", job="made up", step=0)[0] == 422
    assert post("find", **dict(window, site="x"))[0] == 422
    monkeypatch.setattr(live, "start", lambda site, folder, since: started.append((site, since)))
    monkeypatch.setattr("atmo3d_radar.tool._now", lambda: T[1])
    started = []
    got = post("live", site="KTLX")[1]
    got = post("live", **got["next"])[1]
    assert got["follow"] and started == [("KTLX", T[1])]


def test_compare_two_times_and_two_radars(client, tmp_path):
    """A radar run compares with itself at another volume through the service, and with another
    folder only when both are of one radar site."""
    folder = client.info["path"]
    S.write(folder, T[1:2])
    info = client.post("/api/refresh", headers=LOCAL, params=dict(
        source_id=client.info["source"], folder=folder)).json()
    assert len(info["times"]) == 2, info
    ask = dict(source_id=info["source"], folder=folder)
    ref = client.post("/api/reference", headers=LOCAL, params=ask)
    assert ref.status_code == 200, ref.text
    assert not ref.json().get("interpolated")
    r = client.get("/api/map", headers=LOCAL, params=dict(
        t=1, fill="reflectivity", fk=0, contour="", source_id=info["source"],
        reference_id=ref.json()["source"], reference_t=0))
    assert r.status_code == 200, r.text
    assert b"A \\u2212 B" in r.content  # (the label, in the reply's JSON)


def test_place_issue_for_radars():
    from types import SimpleNamespace as N
    from atmo3d.api.service import place_issue
    from atmo3d_radar import beam

    def radar(lat):
        return N(grid=False, model="radar", geo=lat and beam.geo(lat, -97.0))

    a = radar(35.0)
    assert place_issue(a, a) == "" and place_issue(a, radar(35.0)) == ""
    assert "origin" in place_issue(a, radar(36.0))
    assert "location" in place_issue(a, radar(None))
    assert "same model" in place_issue(a, N(grid=True, model="cm1", geo=None))
