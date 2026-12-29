"""Explore's views sent to the Figures Studio (atmo3d.api.sending), and the storm tracks figures keep."""
import csv
import json
import os

import pytest

pytest.importorskip("fastapi")

from test_api_studio import app, edit, file, preview, studio  # noqa: E402, F401  (fixtures)

T = 6


@pytest.fixture
def info(studio):  # noqa: F811
    return studio.get("/api/run").json()


def track_of(info, dx=0.0, n=None):
    x0, x1, y0, y1 = info["extent"]
    times = range(len(info["times"]) if n is None else n)
    return dict(name="Storm 1", fixes={str(t): dict(x=(x0 + x1) / 2 + 0.3 * t + dx, y=(y0 + y1) / 2 + 0.1 * t)
                                       for t in times})


def views(info):
    """One of each kind, as the browser sends them."""
    x0, x1, y0, y1 = info["extent"]
    at = dict(t=T, time=info["times"][T], track=track_of(info))
    w = next(f["name"] for f in info["fields"] if f["name"] in ("winterp", "w"))
    box = [x0 + 5, x1 - 5, y0 + 5, y1 - 5]
    return dict(
        map=dict(at, kind="map", version=1, source=info["source"], box=box,
                 fill=dict(field=info["fill"], k=0, lo=0, hi=60), wind=dict(frame="storm", style="arrows", k=0)),
        section=dict(at, kind="section", line=[x0 + 5, y0 + 5, x1 - 5, y1 - 5], field=w, top=12.0, cmap="RdBu_r",
                     shown=dict(lo=-20, hi=20), contours=[dict(levels=[20, 40])],
                     style=dict(contours=[dict(field="dbz", levels="auto", color="#123456")],
                                vectors=dict(vector="wind", frame="ground", across=28))),
        soundings=dict(at, kind="soundings", parcel="sb", motion="track", points=[
            dict(t=T, x=(x0 + x1) / 2, y=(y0 + y1) / 2), dict(t=T, x=0, y=0, box=[x0 + 5, x0 + 15, y0 + 5, y0 + 9])]),
        plots=dict(at, kind="plots", plots=[dict(source="", what="series", title="Max w", field=w, level=5,
                                                 statistic="max", threshold=0, values=[1.0] * len(info["times"]))]),
        scene=dict(at, kind="scene", box=box, ztop=12, exag=2, surfaces=[dict(field="dbz", iso=30, color="#7dd3fc", opacity=0.5)],
                   arrows="storm", floor="dbz", camera=dict(position=[0, -80, 40], target=[1, 2, 10])))


def layers(doc, n):
    from atmo3d.figures import draw
    return [lay for _, lay in draw.panel_layers(doc, doc["panels"][n])]


def send(client, info, view, to="new", status=200, name="View"):
    r = client.post("/api/studio/send", json=dict(source=info["source"], name=name, to=to,
                                                  rev=client.figure["rev"], view=view))
    assert r.status_code == status, r.text
    if status == 200:
        client.figure = r.json()
    return r.json()


@pytest.mark.parametrize("kind", ["map", "section", "soundings", "plots", "scene"])
def test_each_view_opens(studio, info, kind):  # noqa: F811
    send(studio, info, views(info)[kind])
    p, = file(studio)["panels"]
    assert p["kind"] == dict(map="plan", section="xsec", soundings="sounding", plots="line", scene="scene")[kind]
    assert p["sent"] == ("" if kind == "plots" else "View")
    run, = file(studio)["runs"]
    assert len(run["fixes"]["points"]) == len(info["times"]) and run["fixes"]["name"] == "Storm 1"
    if kind != "scene":  # (needs a renderer)
        assert not preview(studio)["missing"]


def test_a_new_3d_panel_starts_as_explores(studio, info):  # noqa: F811
    view = dict(views(info)["scene"], surfaces=[dict(field="dbz", iso=45, color="#ff0000", opacity=0.5)])
    layout = dict(panels=[dict(kind="plan", cell=[0, 0, 1, 1]), dict(kind="scene", cell=[0, 1, 1, 1])])
    values = lambda: [i["val"] for i in file(studio)["kinds"]["scene"]["scene3d"]["isos"]]  # noqa: E731

    def ask(what, body, status=200):
        r = studio.post("/api/studio/" + what, json=body)
        assert r.status_code == status, r.text
        studio.figure = r.json()

    add = lambda **scene: ask("edit", dict(  # noqa: E731
        rev=studio.figure["rev"], edit=dict(action="add", kind="scene"), **scene))
    now = dict(scene=dict(source=info["source"], view=view))
    add(**now)
    scene = file(studio)["kinds"]["scene"]["scene3d"]
    assert values() == [45] and scene["ztop"] == 12 and scene["box"] == view["box"]
    add(scene=dict(source=info["source"], view=dict(view, ztop=5)))  # (the second is as the first)
    assert file(studio)["kinds"]["scene"]["scene3d"]["ztop"] == 12
    ask("open", dict(layout=layout, **now))
    assert values() == [45]
    ask("open", dict(layout=layout))  # (Explore's is closed)
    assert values() == [30] and not studio.figure["note"]
    masked = dict(view, surfaces=[dict(view["surfaces"][0], mask=dict(field="dbz", op=">=", value=20))])
    ask("open", dict(layout=layout, scene=dict(source=info["source"], view=masked)))
    assert values() == [30] and "mask" in studio.figure["note"]


def test_added_and_sent_again(studio, info):  # noqa: F811
    v = views(info)
    send(studio, info, v["map"])
    before = file(studio)
    for kind in ("section", "soundings", "plots", "scene"):
        send(studio, info, v[kind], "add")
    doc = file(studio)
    assert [p["kind"] for p in doc["panels"]] == ["plan", "xsec", "sounding", "line", "scene"]
    assert doc["panels"][0] == dict(before["panels"][0], cell=doc["panels"][0]["cell"]) and len(doc["runs"]) == 1

    pid = studio.figure["panels"][1]["id"]
    edit(studio, "title", panel=pid, text="Mine")
    send(studio, info, dict(v["section"], top=8.0, line=[0, 0, 5, 5]), pid)
    doc = file(studio)
    p = doc["panels"][1]
    ztop = (p.get("opts") or {}).get("xsec", {}).get("ztop", doc["kinds"]["xsec"]["xsec"]["ztop"])
    assert (p["id"], p["title"], ztop, doc["sections"][p["section"]]["b"]) == (pid, "Mine", 8.0, [5, 5])
    send(studio, info, v["soundings"], pid)  # (another kind: its cell)
    assert file(studio)["panels"][-1]["cell"] == p["cell"] or any(
        q["cell"] == p["cell"] and q["kind"] == "sounding" for q in file(studio)["panels"])
    assert studio.post("/api/studio/send", json=dict(source=info["source"], name="", to=0, rev=0,
                                                     view=v["map"])).status_code == 409


def test_map_area_is_its_own(studio, info):  # noqa: F811
    """A second map's area does not move the first's."""
    v = views(info)["map"]
    send(studio, info, v)
    send(studio, info, dict(v, box=[0, 5, 0, 5]), "add")
    doc = file(studio)
    assert doc["kinds"]["plan"]["domain"]["box"] == v["box"]
    assert doc["panels"][1]["opts"]["domain"]["box"] == [0, 5, 0, 5]


def test_series_is_what_explore_computed(studio, info):  # noqa: F811
    v = views(info)["plots"]
    ask = dict(source=info["source"], field=v["plots"][0]["field"], level=5, statistic="max", threshold=0, start=0)
    values = []
    while len(values) < len(info["times"]):
        values += studio.post("/api/series", json=dict(ask, start=len(values))).json()
    send(studio, info, v)
    entry, = file(studio)["panels"][0]["layers"]
    assert entry["recipe"]["z"] == pytest.approx(info["z"][5], abs=1e-3) and "table" not in entry
    from atmo3d.core import models, series
    from atmo3d.core.fields import Fields
    run = models.open_run(info["path"])
    F = Fields(run)
    ds, errors = series.compute(run, F, entry["recipe"], series.cached(run, entry["recipe"]))
    assert not errors and list(ds["value"].values) == pytest.approx(values, rel=1e-4)

    # What Figures cannot make again goes as its values.
    part = dict(v["plots"][0], statistic="above", values=[None, *[2.0] * (len(info["times"]) - 1)])
    send(studio, info, dict(v, plots=[part]))
    entry, = file(studio)["panels"][0]["layers"]
    assert entry["source"] == "table" and entry["table"]["v"][:2] == [None, 2.0] and entry["units"] == "%"
    assert "cannot make" in send(studio, info, dict(v, plots=[dict(part, what="profile")]), status=422)["detail"]


def test_storm_motion_is_needed_and_not_mixed(studio, info):  # noqa: F811
    v = views(info)["map"]
    assert "tracked motion" in send(studio, info, dict(v, track=None), status=422)["detail"]
    srh = next((f["name"] for f in info["fields"] if f["name"].startswith("srh")), None)
    if srh:
        mixed = dict(v, fill=dict(field=srh, k=0, lo=0, hi=500))
        assert "separately" in send(studio, info, mixed, status=422)["detail"]
        send(studio, info, dict(mixed, wind=None))  # (Explore draws it from the grid's motion)
        assert "fixes" not in file(studio)["runs"][0]
        send(studio, info, v, "add")
        assert len(file(studio)["runs"]) == 2


def test_another_storm_is_another_run_entry(studio, info):  # noqa: F811
    v = views(info)["map"]
    send(studio, info, v)
    before = file(studio)
    send(studio, info, dict(v, track=dict(track_of(info, 3.0), name="Storm 2")), "add")
    doc = file(studio)
    assert doc["runs"][0] == before["runs"][0] and doc["runs"][1]["label"].endswith("Storm 2")
    assert [p["run"] for p in doc["panels"]] == ["r0", "r1"]


def test_track_stays_until_asked(studio, info, tmp_path):  # noqa: F811
    path = tmp_path / "track.csv"

    def write(dx):
        with open(path, "w", newline="") as f:
            out = csv.writer(f)
            out.writerow(["time_s", "x_km", "y_km"])
            out.writerows([ts, dx + 0.1 * n, 1.0] for n, ts in enumerate(info["times"]))
    write(0.0)
    doc = file(studio)
    doc["runs"][0].update(track=str(path))
    studio.figure = studio.post("/api/studio/open", json=dict(doc=doc)).json()
    first = file(studio)["runs"][0]["fixes"]["points"]
    assert first[0][1:] == [0.0, 1.0] and not studio.figure["tracks"][0]["changed"]
    write(5.0)
    os.utime(path, (1, 1))
    edit(studio, "title", text="later")
    assert studio.figure["tracks"][0]["changed"] and file(studio)["runs"][0]["fixes"]["points"] == first
    edit(studio, "track", run="r0")
    assert file(studio)["runs"][0]["fixes"]["points"][0][1:] == [5.0, 1.0]
    assert not studio.figure["tracks"][0]["changed"]

    edit(studio, "track", run="r0", track=track_of(info))  # (Explore's instead)
    entry = file(studio)["runs"][0]
    assert entry["track"] == "viewer" and studio.figure["tracks"][0]["name"] == "Storm 1"
    from atmo3d.figures import spec as fg
    assert fg.frozen(entry) and not fg.frozen(dict(entry, path="/elsewhere"))
    json.dumps(entry)


@pytest.mark.parametrize("what, kind", [("distribution", "dist"), ("profile", "th")])
def test_other_plots(studio, info, what, kind):  # noqa: F811
    v = views(info)["plots"]
    send(studio, info, dict(v, plots=[dict(v["plots"][0], what=what)]))
    assert file(studio)["panels"][0]["kind"] == kind and not preview(studio)["missing"]


def test_section_minus_an_output(studio, info):  # noqa: F811
    v = views(info)["section"]
    send(studio, info, dict(v, style=dict(v["style"], minus=dict(t=T - 1))))
    lay = layers(file(studio), 0)[0]
    assert lay["minus"]["time_s"] == info["times"][T - 1] and not preview(studio)["missing"]


def test_parcels_keep_their_ids(studio, info):  # noqa: F811
    if not info["native_parcels"]:
        pytest.skip("no parcels")
    v = views(info)
    sample = info["times"][T]
    sets = [dict(name=n, ids=ids, selected=sample, sample=sample, color=c)
            for n, ids, c in (("A", [5, 2, 9], None), ("B", [1], "#ff0000"))]
    at = {k: v["map"][k] for k in ("t", "time")}
    send(studio, info, dict(at, kind="parcels", parcels=sets))
    first, _ = file(studio)["panels"][0]["layers"]
    assert first["source"] == "parcels" and first["ids"] == [5, 2, 9]
    assert not preview(studio)["missing"]
    send(studio, info, dict(v["map"], parcels=sets[0], compared=sets[1:]), "add")
    drawn = [x for x in layers(file(studio), 1) if x["type"] == "parcels"]
    assert [x["ids"] for x in drawn] == [[5, 2, 9], [1]] and drawn[1]["color"] == "#ff0000"
    assert not preview(studio)["missing"]
    send(studio, info, dict(v["scene"], parcels=sets), "add")
    scene = file(studio)["panels"][2]
    assert "[5, 2, 9]" in json.dumps([scene, file(studio)["kinds"]["scene"]])


def test_log_colours_go_with_the_fill(studio, info):  # noqa: F811
    v = views(info)
    send(studio, info, dict(v["map"], fill=dict(v["map"]["fill"], lo=0.1, hi=100, log=True)))
    lay = layers(file(studio), 0)[0]
    assert (lay["scale"], lay["vmin"], lay["vmax"]) == ("log", 0.1, 100)
    send(studio, info, dict(v["section"], style=dict(v["section"]["style"], log=True)))
    assert layers(file(studio), 0)[0]["scale"] == "log"
