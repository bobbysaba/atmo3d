"""What the 2.x editor does that is not a setting, from the Figures Studio's own buttons
(atmo3d.api.doing): every one that is offered works, and does what it says."""
import json
import os
import shutil

import pytest

from test_api_studio import DEMO, app, edit, file, inspect, studio  # noqa: F401


@pytest.fixture
def every(studio, tmp_path, monkeypatch):  # noqa: F811
    """A figure of every kind of panel, of two runs (the demo, and a copy of it)."""
    import figure_samples as samples
    other = tmp_path / "other"
    os.makedirs(other)
    for name in os.listdir(DEMO):
        path = os.path.join(DEMO, name)
        if os.path.isfile(path):
            (os.symlink if name.endswith(".nc") else shutil.copy)(os.path.abspath(path), other / name)
    # (a third to add: the runs offered are otherwise whatever this machine opened before)
    spare = tmp_path / "spare"
    shutil.copytree(other, spare, symlinks=True)
    monkeypatch.setattr("atmo3d.registry.recent_runs", lambda: [str(spare)])
    doc = samples.every_kind()
    # (fields the demo has, and a track through its storm, so that every panel draws something)
    doc = json.loads(json.dumps(doc).replace('"w"', '"winterp"').replace("[3000.0]", "[3600.0]"))
    track = tmp_path / "track.csv"
    track.write_text("time_s,x_km,y_km\n" + "".join(f"{t},{-15 + t / 600},{5 + t / 600}\n" for t in range(0, 7201, 600)))
    for r, path in zip(doc["runs"], (os.path.abspath(DEMO), str(other))):
        r.update(path=path, track=str(track))
    studio.figure = studio.post("/api/studio/open", json=dict(doc=doc)).json()
    assert len(studio.figure["panels"]) == 12, studio.figure
    return studio


def does(client, node, tool, key=None):
    """{label: button} at a place, or of one of its groups."""
    shown = inspect(client, node, tool=tool)
    held = shown if key is None else next(g for g in shown["groups"] if g["key"] == key)
    return {d["label"]: d for d in held.get("does") or []}


def do(client, button, choice=None, status=200):
    arg = button.get("arg") if choice is None else next(v for k, v in button["menu"] if choice in k)
    return edit(client, "do", status, what=button["what"], at=button["at"], arg=arg)


def panel(client, pid):
    return next(p for p in file(client)["panels"] if p["id"] == pid)


def test_every_button_works_or_says_why(every):
    """Pressed one after another, each from the same figure and drawn from what is there."""
    seen, start = set(), file(every)
    nodes = ["figure", *dict.fromkeys(f"kind:{p['kind']}" for p in start["panels"]), *(f"panel:{p['id']}" for p in start["panels"])]
    for node in nodes:
        for tool, _ in inspect(every, node)["tabs"]:
            shown = inspect(every, node, tool=tool)
            for d in [*(shown.get("does") or []), *(d for g in shown["groups"] for d in g["does"])]:
                for arg in [v for _, v in d["menu"][:3]] if "menu" in d else [d["arg"]]:
                    r = every.post("/api/studio/edit", json=dict(rev=every.figure["rev"], edit=dict(
                        action="do", what=d["what"], at=d["at"], arg=arg)))
                    assert r.status_code in (200, 422), (d, r.text)
                    assert r.status_code == 200 or r.json()["detail"], d
                    if r.status_code == 200:
                        every.figure = r.json()
                        seen.add(d["what"])
                        if file(every) != start:
                            every.figure = every.post("/api/studio/step", params=dict(rev=every.figure["rev"], way="undo")).json()
                            assert file(every) == start, d
    from atmo3d.api.doing import DOES
    # (these need what this figure has not: their own tests, and tests/cm1/test_parcels.py)
    assert set(DOES) - seen <= {"seed_all", "match_bar", "section_remove", "split_shared", "section_apart", "copy_look", "entry_move"}, set(DOES) - seen


def test_runs(every, tmp_path):
    third = tmp_path / "third"
    shutil.copytree(tmp_path / "other", third, symlinks=True)
    top = does(every, "figure", "runs")["+ Run…"]
    edit(every, "do", what="run_add", at=top["at"], arg=str(third))
    assert [r["path"] for r in file(every)["runs"]][2] == str(third)
    edit(every, "do", 422, what="run_add", at=top["at"], arg=str(third))  # (there already)
    edit(every, "do", 422, what="run_add", at=top["at"], arg=str(tmp_path / "none"))
    do(every, does(every, "figure", "runs")["Line runs up by…"], "Output number")
    assert all(r["outputs_s"] for r in file(every)["runs"])
    rid = file(every)["runs"][2]["id"]
    do(every, does(every, "figure", "runs", f"run:{rid}")["Remove run"])
    assert len(file(every)["runs"]) == 2


def test_a_sector_of_a_panels_own_is_drawn(every):
    """It has a setting called ref, as a shared layer's item does."""
    from atmo3d.figures import draw
    doc = file(every)
    assert "sector" in [lay["type"] for _, lay in draw.panel_layers(doc, doc["panels"][0])]
    names = [g["title"] for g in inspect(every, "panel:0", tool="layers")["groups"]]
    assert any("Sector" in n for n in names)
    n = len(panel(every, 1)["layers"])
    for kind in ("track", "line", "sector"):
        edit(every, "layers", at=dict(level="panel", kind="plan", pid=1), how="add", type=kind)
    assert [x["type"] for x in panel(every, 1)["layers"][n:]] == ["track", "line", "sector"]
    edit(every, "layers", 422, at=dict(level="panel", kind="xsec", pid=2), how="add", type="sector")


def test_layers_in_panels_and_looks(every):
    lid = "l0"
    do(every, does(every, "kind:plan", "layers", f"s:{lid}")["In panels…"], "b")
    assert panel(every, 1)["layers"][0]["over"]["on"] is False  # (kept there, off, with what it changed)
    do(every, does(every, "kind:plan", "layers", f"s:{lid}")["In panels…"], "b")
    assert panel(every, 1)["layers"][0]["over"] == dict(cmap="Reds")
    edit(every, "layers", at=dict(level="kind", kind="plan", layer=lid), how="copy")
    copy = next(i for i in file(every)["layers"] if i not in ("l0", "l1"))
    edit(every, "set", at=dict(level="kind", kind="plan", layer=lid), row="layer.cmap~fill", value="magma")
    button = does(every, "kind:plan", "layers", f"s:{lid}")["Copy its look to…"]
    edit(every, "do", what="copy_look", at=button["at"], arg=copy)
    assert file(every)["layers"][copy]["cmap"] == "magma"
    edit(every, "set", at=dict(level="panel", kind="plan", pid=0, layer=0), row="layer.cmap~fill", value="Reds")
    assert panel(every, 0)["layers"][0]["over"]
    do(every, does(every, "panel:0", "layers", "p:0:0")["↺ As shared"])
    assert not panel(every, 0)["layers"][0]["over"]


def test_3d_items_and_sections(every):
    scene = lambda: file(every)["kinds"]["scene"]["scene3d"]["isos"]  # noqa: E731
    do(every, does(every, "kind:scene", "layers")["+ Isosurface"])
    assert len(scene()) == 2 and scene()[0]["val"] == 40.0
    do(every, does(every, "kind:scene", "layers", "scene:None:isos:0")["↓"])
    assert scene()[1]["val"] == 40.0
    do(every, does(every, "kind:scene", "layers", "scene:None:isos:0")["Remove"])
    assert [x["val"] for x in scene()] == [40.0]
    do(every, does(every, "panel:2", "layers")["New section here"])
    doc = file(every)
    assert len(doc["sections"]) == 2 and doc["sections"][panel(every, 2)["section"]]["orient"] == "y"
    do(every, does(every, "kind:xsec", "layers", "sec:s0")["Remove"])
    assert list(file(every)["sections"]) == [panel(every, 2)["section"]]


def test_a_row_is_set_at_once(every):
    """Every panel of the kind in the row, and none elsewhere."""
    assert ["Row 1", "row:0"] in inspect(every, "panel:0")["ladder"]
    shown = inspect(every, "row:0", tool="look")
    at = next(g for g in shown["groups"])["where"]
    assert at["line"] == "row:0"
    edit(every, "set", at=at, row="look.axes.xlabel", value="east")
    assert [p["id"] for p in file(every)["panels"] if ((p.get("opts") or {}).get("axes") or {}).get("xlabel") == "east"] == [0, 1]
    edit(every, "back", at=at, rows=["look.axes.xlabel"])
    assert not any(((p.get("opts") or {}).get("axes") or {}).get("xlabel") for p in file(every)["panels"])
    edit(every, "set", 422, at=dict(at, line="row:9"), row="look.axes.xlabel", value="east")


def test_the_grid_is_filled(studio):  # noqa: F811
    was = inspect(studio, "figure", tool="layout")["fill"]
    dims, names, times = (was.pop(k) for k in ("dims", "names", "times"))
    first = times[names[0][1]]
    edit(studio, "fill", **dict(was, rows=2, cols=2, row_dim="heights", col_dim="times", heights="1, 4", time_s=first[0][1], every=2))
    ps = file(studio)["panels"]
    assert [(p["z"], p["time_s"]) for p in ps] == [(z, first[k][1]) for z in (1.0, 4.0) for k in (0, 2)]
    edit(studio, "fill", 422, **dict(was, row_dim="times", col_dim="times"))
    edit(studio, "fill", 422, **dict(was, row_dim="none", col_dim="fields", fields=["nothing"]))


def test_your_own_line_and_its_values(studio):  # noqa: F811
    """A series' points changed, left out, added and put back, as the picture draws them."""
    from atmo3d.figures import spec as fg
    studio.figure = studio.post("/api/studio/open", json=dict(layout=dict(panels=[dict(kind="line", cell=[0, 0, 1, 1])]))).json()
    edit(studio, "layers", at=dict(level="panel", kind="line", pid=0), how="add", type="line")
    r = studio.get("/api/studio/preview", params=dict(rev=studio.figure["rev"], draft=True))
    assert r.status_code == 200, r.text
    at = dict(level="panel", kind="line", pid=0, layer=0)

    def table():
        r = studio.get("/api/studio/values", params=dict(rev=studio.figure["rev"], panel=0, layer=0))
        assert r.status_code == 200, r.text
        return r.json()
    rows = table()["rows"]
    assert len(rows) > 3 and any(r["computed"] is not None for r in rows), table()["why"]
    edit(studio, "values", at=at, run=0, how="set", key=rows[1]["key"], value=99.0)
    edit(studio, "values", at=at, run=0, how="set", key=rows[2]["key"], value=None)
    between = (rows[0]["at"] + rows[1]["at"]) / 2
    edit(studio, "values", at=at, run=0, how="add", key=between, value=7.0)
    now = table()["rows"]
    assert now[1]["added"] and now[1]["at"] == pytest.approx(between) and now[1]["yours"] == 7.0
    assert now[2]["yours"] == 99.0 and now[3]["yours"] is None and "yours" not in now[0]
    lay = panel(studio, 0)["layers"][0]
    v, used, gone = fg.apply_edits([1.0] * len(rows), [r["key"] for r in rows], lay, 0)
    assert v[1] == 99.0 and v[2] != v[2] and (used, gone) == (2, 0)
    edit(studio, "values", at=at, run=0, how="back", key=rows[1]["key"])
    assert "yours" not in table()["rows"][2]
    edit(studio, "values", at=at, run=0, how="reset")
    assert not {"edits", "added"} & set(panel(studio, 0)["layers"][0])
    do(studio, does(studio, "panel:0", "layers")["+ Other…"], "Your own data")
    assert panel(studio, 0)["layers"][1]["source"] == "table"
    assert not inspect(studio, "panel:0", tool="layers")["groups"][1]["values"]
    edit(studio, "add", kind="line", at=None)
    do(studio, does(studio, "panel:0", "layers", "p:0:1")["Move to…"], "b")
    assert [len(p["layers"]) for p in file(studio)["panels"]] == [1, 1]


def test_every_kind_edited_saved_reopened_and_exported(every, tmp_path):
    """The saved figure opens as it was, and draws the same picture; the file is the preview's."""
    import io

    import numpy as np
    from PIL import Image

    from test_api_studio_export import save

    def picture():
        r = every.get("/api/studio/image", params=dict(rev=every.figure["rev"]))
        assert r.status_code == 200, r.text
        return np.asarray(Image.open(io.BytesIO(r.content)).convert("RGB")).astype(int)
    edit(every, "set", at=dict(level="figure"), row="export.dpi", value=60)
    before = picture()
    kinds = list(dict.fromkeys(p["kind"] for p in file(every)["panels"]))
    for kind in kinds:
        rows = [(g["where"], r) for g in inspect(every, f"kind:{kind}", tool="look")["groups"] for s in g["sections"]
                for r in s["rows"] if r["id"] in ("look.axes.title_size", "look.time_label.on", "look.letters.size")]
        for at, r in rows[:1]:
            edit(every, "set", at=at, row=r["id"], value=not r["value"] if r["kind"] == "toggle" else 15)
    for p in file(every)["panels"]:
        edit(every, "title", panel=p["id"], text=f"My {p['kind']} {p['id']}")
    after, doc = picture(), file(every)
    r = every.get("/api/studio/preview", params=dict(rev=every.figure["rev"]))
    assert r.status_code == 200 and "this run has no" not in r.text and "no track" not in r.text
    assert before.shape != after.shape or (before != after).any()
    job = save(every, "image", path=str(tmp_path / "all.png"), more=True)
    assert not job["error"], job
    every.figure = every.post("/api/studio/open", json=dict(path=str(tmp_path / "_src" / "all_spec.json"))).json()
    again = file(every)
    for key in ("panels", "layers", "sections", "style", "kinds", "grid", "size", "annotations"):
        assert again.get(key) == doc.get(key), key
    assert [p["title"] for p in again["panels"]] == [f"My {p['kind']} {p['id']}" for p in doc["panels"]]
    with Image.open(tmp_path / "all.png") as im:
        saved = np.asarray(im.convert("RGB")).astype(int)
    assert saved.shape == after.shape and np.abs(saved - after).mean() < 0.5
    assert np.abs(picture() - after).mean() < 0.5
    if out := os.environ.get("ATMO3D_LOOK"):  # (to see it)
        shutil.copytree(tmp_path, out, dirs_exist_ok=True)
