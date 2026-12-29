"""The Figures Studio's service (atmo3d.api.studio): the open figure, its edits and its preview."""
import json
import os
import struct

import pytest

pytest.importorskip("fastapi")

DEMO = os.path.join(os.path.dirname(__file__), "..", "..", "demo_data", "supercell")


@pytest.fixture(scope="module")
def app():
    from atmo3d.api import create_app
    return create_app(DEMO, 1.0, 1)


@pytest.fixture
def studio(app):
    """A client of the page itself, with the example of six maps open."""
    from fastapi.testclient import TestClient
    client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5007),
                        headers={"sec-fetch-site": "same-origin"})
    client.figure = client.post("/api/studio/open", json={}).json()
    assert len(client.figure["panels"]) > 1, client.figure
    return client


def edit(client, action, status=200, **keys):
    r = client.post("/api/studio/edit", json=dict(rev=client.figure["rev"], edit=dict(action=action, **keys)))
    assert r.status_code == status, r.text
    if status == 200:
        client.figure = r.json()
    return r.json()


def file(client):
    return client.get("/api/studio/file").json()


def preview(client, **params):
    r = client.get("/api/studio/preview", params=dict(rev=client.figure["rev"], draft=True, **params))
    assert r.status_code == 200, r.text
    n, = struct.unpack("<I", r.content[:4])
    assert r.content[4 + n:12 + n] == b"\x89PNG\r\n\x1a\n"
    return json.loads(r.content[4:4 + n])


def test_edits_are_the_editors_own(studio):
    from atmo3d.figures.edit import docedit as de
    before = file(studio)
    a, b = studio.figure["panels"][:2]
    want = json.loads(json.dumps(before))
    assert de.place_panel(want, a["id"], b["cell"]) is None
    edit(studio, "place", panel=a["id"], row=b["cell"][0], col=b["cell"][1])
    assert file(studio)["panels"] == want["panels"]
    assert [p["id"] for p in studio.figure["panels"][:2]] == [b["id"], a["id"]]

    edit(studio, "title", panel=a["id"], text="Mature")
    cols = len(studio.figure["grid"]["widths"])
    edit(studio, "shares", key="widths", values=[2] + [1] * (cols - 1))
    edit(studio, "key", part="colorbar", location="left")
    doc = file(studio)
    assert de.panel_by_id(doc, a["id"])["title"] == "Mature"
    assert doc["grid"]["widths"][0] == 2
    assert doc["style"]["colorbar"]["location"] == "left"

    for _ in range(4):
        r = studio.post("/api/studio/step", params=dict(rev=studio.figure["rev"], way="undo"))
        studio.figure = r.json()
    assert file(studio) == before and studio.figure["redo"]


def test_refusals_change_nothing(studio, app):
    from fastapi.testclient import TestClient
    before, a = file(studio), studio.figure["panels"][0]
    edit(studio, "place", 422, panel=a["id"], row=99, col=0)
    edit(studio, "shares", 422, key="widths", values=[1, 0])
    edit(studio, "key", 422, part="colorbar", location="upper left")
    edit(studio, "mark", 409, index=0, panel=a["id"], grip="all", start=[0, 0], end=[1, 1])  # (not drawn yet)
    rev = studio.figure["rev"]
    old = dict(rev=rev - 1, edit=dict(action="title", text="late"))
    assert studio.post("/api/studio/edit", json=old).status_code == 409
    assert studio.get("/api/studio/preview", params=dict(rev=rev - 1)).status_code == 409
    assert studio.post("/api/studio/open", json=dict(doc=dict(version=3))).status_code == 422
    assert TestClient(app).post("/api/studio/open", json={}).status_code == 403
    assert file(studio) == before and studio.get("/api/studio/doc").json()["rev"] == rev


def test_own_code_waits(studio):
    doc = dict(file(studio), code=dict(on=True, text="raise SystemExit"))
    r = studio.post("/api/studio/open", json=dict(doc=doc)).json()
    assert "off" in r["note"] and file(studio)["code"]["on"] is False


def test_preview_places_and_marks(studio):
    a = studio.figure["panels"][0]
    doc = file(studio)
    doc["annotations"] = [dict(kind="text", panel=a["id"], coords="axes", x=0.5, y=0.5, text="A")]
    studio.figure = studio.post("/api/studio/open", json=dict(doc=doc)).json()
    pic = preview(studio)
    boxes = {i: b for i, b in pic["boxes"]}
    assert set(boxes) == {p["id"] for p in studio.figure["panels"]}
    assert all(0 <= left < right <= 1 and 0 <= top < bottom <= 1 for left, right, top, bottom in boxes.values())
    assert any(p["part"] == "colorbar" for p in pic["parts"])
    assert [c[:2] for c in pic["cells"]] == [p["cell"][:2] for p in studio.figure["panels"]]

    mark, = pic["marks"]
    x, y = mark["grips"]["all"]
    edit(studio, "mark", index=0, panel=a["id"], grip="all", start=[x, y], end=[x + 0.05, y])
    moved = file(studio)["annotations"][0]
    assert moved["x"] > 0.5 and moved["y"] == pytest.approx(0.5, abs=1e-3)

    times = studio.figure["times"]
    if times:  # (another time is drawn without moving the figure, until it is kept)
        frame = next(i for i in range(len(times["labels"])) if i != times["at"])
        before = file(studio)["panels"]
        assert preview(studio, frame=frame)["frame"] == frame
        assert file(studio)["panels"] == before
        edit(studio, "keep_time", frame=frame)
        assert file(studio)["panels"] != before


def test_explore_map_opens(studio):
    info = studio.get("/api/run").json()
    frame = dict(version=1, source=info["source"], t=0, time=info["times"][0], box=info["extent"],
                 fill=dict(field=info["fill"], k=0, lo=0, hi=75))
    doc = studio.post("/api/figure", json=frame)
    assert doc.status_code == 200, doc.text
    figure = studio.post("/api/studio/open", json=dict(doc=doc.json())).json()
    assert len(figure["panels"]) == 1 and figure["undo"]


# ------------------------------------------------------------ the inspector
def inspect(client, node, **at):
    r = client.get("/api/studio/inspect", params=dict(rev=client.figure["rev"], node=node, **at))
    assert r.status_code == 200, r.text
    return r.json()


def rows(shown):
    return {(g["key"], r["id"]): (g["where"], r) for g in shown["groups"] for s in g["sections"] for r in s["rows"]}


def test_every_setting_of_2x_is_offered_and_takes_its_own_value(studio):
    """On a figure of every kind of panel and layer: what the 2.x drawers show somewhere, the
    inspector does too (but the values table and the export's); and every choice and
    value a control shows can be sent back."""
    from atmo3d.api.inspector import At, Offers, left_out
    from atmo3d.api.studio import Studio
    from atmo3d.figures import schema as S
    from atmo3d.registry import Registry
    from atmo3d.figures.edit import places as P
    import figure_samples as samples
    doc = samples.every_kind()
    for r in doc["runs"]:
        r["path"] = DEMO
    studio.figure = studio.post("/api/studio/open", json=dict(doc=doc)).json()
    doc = file(studio)
    reg = Registry(None, 1.0, 1)
    here = Studio(lambda: reg)
    here.use(*reg.get(DEMO))
    here.doc = doc
    offers = Offers(here, doc)
    seen, wrong = {}, []
    for node in ["figure", *dict.fromkeys(f"kind:{p['kind']}" for p in doc["panels"]),
                 *(f"panel:{p['id']}" for p in doc["panels"]), "inset:0:7", "bar:0"]:
        for tool, _ in inspect(studio, node)["tabs"] or [["", ""]]:
            for (_, rid), (at, r) in rows(inspect(studio, node, tool=tool)).items():
                seen[rid, str(at)] = (S.BY_KEY[rid], at, r)
    for row, at, r in seen.values():
        where = At(**at).where(doc)
        for v in [o[1] for o in r["options"]] if r["kind"] == "choice" else [r["value"]]:
            if v in (None, "") and r["kind"] == "colour" or v is None or isinstance(v, dict) or str(v).startswith("f:") or r["kind"] == "field" and v not in offers.F or \
                    r["kind"] == "choice" and r["options"][-1][0].endswith("(this figure's)") and v == r["value"]:
                continue  # (blank; a track or parcel file; what this run lacks: left as it is, not chosen again)
            try:
                got = offers.shown(row, offers.typed(row, where, v))
            except ValueError as e:
                wrong.append((row.id, at, v, str(e)))
                continue
            if json.loads(json.dumps(got)) != v:
                wrong.append((row.id, at, v, got))
    assert not wrong
    want = {r.id for _, w, part in samples.places(doc) for r in P.rows_at(doc, w, part)
            if S.offered(r, doc, w) and not left_out(r) and P.tool_of(r)}
    assert not want - {rid for rid, _ in seen}


def test_a_setting_is_the_drawers_own(studio):
    """Set and taken back through the API, as schema/where.py does it."""
    from atmo3d.figures import schema as S
    from atmo3d.figures.schema import where as W
    before, pid = file(studio), studio.figure["panels"][1]["id"]
    at = dict(level="panel", kind="plan", pid=pid)
    want = json.loads(json.dumps(before))
    W.write(want, S.BY_KEY["look.axes.xlabel"], W.Where(**at), "x here")
    edit(studio, "set", at=at, row="look.axes.xlabel", value="x here")
    assert file(studio)["panels"] == want["panels"]
    where, r = rows(inspect(studio, f"panel:{pid}", tool="look"))["look", "look.axes.xlabel"]
    assert r["own"] and r["value"] == "x here" and where["pid"] == pid
    edit(studio, "back", at=at, rows=["look.axes.xlabel"])
    assert file(studio) == before


def test_a_colorbar_is_in_one_place(studio):
    pid = studio.figure["panels"][2]["id"]
    shown = inspect(studio, f"bar:{pid}")
    assert "share" in shown["scope"] and [g["key"] for g in shown["groups"]] == ["bar:colours", "bar:label", "bar:all"]
    at, r = rows(shown)["bar:colours", "layer.cmap~fill"]
    edit(studio, "set", at=at, row=r["id"], value="viridis")
    assert {next(iter(rows(inspect(studio, f"bar:{p['id']}"))["bar:colours", "layer.cmap~fill"][1:]))["value"]
            for p in studio.figure["panels"]} == {"viridis"}
    at, r = rows(shown)["bar:label", "panels[].colorbar.cbar_label"]
    edit(studio, "set", at=at, row=r["id"], value="Z (dBZ)")
    assert inspect(studio, f"panel:{pid}", part="xlabel")["focus"] == "look.axes.xlabel"


def test_settings_refused(studio):
    before, pid = file(studio), studio.figure["panels"][0]["id"]
    figure, panel = dict(level="figure"), dict(level="panel", kind="plan", pid=pid)
    lid = next(iter(before["layers"]))
    fill = dict(level="kind", kind="plan", layer=lid)
    for at, row, value in ((figure, "code.on", "yes"), (figure, "code.text", 1), (figure, "no.such", 1),
                           (dict(panel, pid=99), "panels[].title", "x"), (dict(panel, layer=99), "layer.on", True),
                           (fill, "layer.cmap~fill", "nope"), (fill, "layer.field", "nope"),
                           (fill, "layer.vmin~fill", "abc"), (fill, "layer.alpha~fill", 7),
                           (figure, "size", [0, 6]), (panel, "layer.cmap~fill", "viridis")):
        edit(studio, "set", 422, at=at, row=row, value=value)
    assert file(studio) == before


def test_layers_are_added_moved_and_removed(studio):
    kind = dict(level="kind", kind="plan")
    start = list(file(studio)["layers"])
    edit(studio, "layers", at=kind, how="add", type="shade")
    new = next(i for i in file(studio)["layers"] if i not in start)
    edit(studio, "layers", 422, at=dict(kind, layer=new), how="up" if len(start) == 0 else "down")
    edit(studio, "layers", at=dict(kind, layer=new), how="up")
    assert list(file(studio)["layers"]).index(new) == len(start) - 1
    edit(studio, "layers", at=dict(kind, layer=new), how="remove")
    assert list(file(studio)["layers"]) == start
    pid = studio.figure["panels"][0]["id"]
    edit(studio, "layers", at=dict(level="panel", kind="plan", pid=pid, layer=0), how="copy")
    assert [len(p["layers"]) for p in file(studio)["panels"][:2]] == [len(start) + 1, len(start)]


def test_find_goes_to_a_setting(studio):
    pid = studio.figure["panels"][0]["id"]
    hits = studio.get("/api/studio/find", params=dict(rev=studio.figure["rev"], q="colormap", node=f"panel:{pid}")).json()
    hit = hits[0]
    shown = inspect(studio, hit["node"], tool=hit["tool"], row=hit["row"])
    assert shown["focus"] == hit["row"] and any(rid == hit["row"] for _, rid in rows(shown))


# ------------------------------------------------------------ layout
def cells(client):
    return {p["letter"]: p["cell"] for p in client.figure["panels"]}


def new(client, *panels, **more):
    r = client.post("/api/studio/open", json=dict(layout=dict(panels=[dict(kind=k, cell=c) for k, c in panels], **more)))
    assert r.status_code == 200, r.text
    client.figure = r.json()


def test_two_maps_over_a_full_width_series_from_nothing(studio):
    new(studio, ("plan", [0, 0, 1, 1]), ("plan", [0, 1, 1, 1]), ("line", [1, 0, 1, 2]), heights=[0.63, 0.37])
    assert [p["type"] for p in studio.figure["panels"]] == ["plan", "plan", "line"]
    assert list(cells(studio).values()) == [[0, 0, 1, 1], [0, 1, 1, 1], [1, 0, 1, 2]]
    pid = studio.figure["panels"][2]["id"]
    assert inspect(studio, f"panel:{pid}", tool="layers")["add"] == [["Series", "line"]]
    edit(studio, "layers", at=dict(level="panel", kind="line", pid=pid), how="add", type="line")
    assert studio.figure["panels"][2]["layers"]
    pic = preview(studio)
    assert {i for i, _ in pic["boxes"]} == {p["id"] for p in studio.figure["panels"]} and not pic["missing"]


def test_narrow_panels_of_several_kinds_start_with_their_labels_above(studio):
    """Three across, a letter and a time label do not fit side by side in a panel."""
    new(studio, ("plan", [0, 0, 1, 1]), ("xsec", [0, 1, 1, 1]), ("dist", [0, 2, 1, 1]))
    for p in file(studio)["panels"]:
        assert p["opts"]["letters"]["loc"] == "above left" and p["opts"]["time_label"]["loc"] == "above right"
    new(studio, ("plan", [0, 0, 1, 1]), ("xsec", [0, 1, 1, 1]))
    assert not any("letters" in (p.get("opts") or {}) for p in file(studio)["panels"])


def test_split_and_merge_move_nothing_else(studio):
    new(studio, ("plan", [0, 0, 1, 1]), ("plan", [0, 1, 1, 1]), ("plan", [1, 0, 1, 2]), heights=[2, 1])
    before, size = cells(studio), file(studio)["size"]
    a, b, c = (p["id"] for p in studio.figure["panels"])
    edit(studio, "split", panel=a, way="across")
    assert studio.figure["pick"] not in (a, b, c) and studio.figure["grid"]["widths"] == [0.5, 0.5, 1]
    assert cells(studio) == dict(a=[0, 0, 1, 1], b=[0, 1, 1, 1], c=[0, 2, 1, 1], d=[1, 0, 1, 3])
    edit(studio, "split", panel=c, way="across")  # (a line is at its middle already)
    assert cells(studio)["d"] == [1, 0, 1, 2] and cells(studio)["e"] == [1, 2, 1, 1]
    edit(studio, "merge", panel=c, side="right")
    edit(studio, "merge", 422, panel=b, side="below")  # (the wide one does not line up)
    edit(studio, "merge", 422, panel=b, side="right")
    edit(studio, "merge", panel=a, side="right")
    assert cells(studio) == before and file(studio)["size"] == size
    assert studio.figure["grid"] == dict(widths=[1, 1], heights=[2, 1])
    ref = [x["ref"] for x in file(studio)["panels"][0]["layers"]]
    edit(studio, "split", panel=a, way="down")
    assert [x["ref"] for x in file(studio)["panels"][-1]["layers"]] == ref  # (linked)
    assert studio.figure["grid"]["heights"] == [1, 1, 1] and file(studio)["size"] == size


def test_panels_of_every_kind_are_added_copied_and_removed(studio):
    new(studio, ("plan", [0, 0, 1, 1]))
    first = studio.figure["panels"][0]["id"]
    edit(studio, "panel", 422, panel=first, how="remove")
    for n, (_, kind) in enumerate(studio.figure["kinds"]):
        edit(studio, "add", kind=kind, at="col" if len(studio.figure["grid"]["widths"]) < 4 else "row" if n == 7 else None)
        assert next(p for p in studio.figure["panels"] if p["id"] == studio.figure["pick"])["type"] == kind
    pic = preview(studio)
    assert len(pic["boxes"]) == len(studio.figure["panels"]) == 1 + len(studio.figure["kinds"])
    assert pic["undrawn"] == [p["id"] for p in studio.figure["panels"] if p["type"] == "th"]  # (no series yet)
    edit(studio, "panel", panel=first, how="copy")
    copy = studio.figure["pick"]
    edit(studio, "panel", panel=copy, how="kind", kind="dist")
    at = next(p for p in studio.figure["panels"] if p["id"] == studio.figure["pick"])
    assert at["type"] == "dist"
    edit(studio, "panel", panel=at["id"], how="remove")
    assert all(p["cell"] != at["cell"] for p in studio.figure["panels"])
    edit(studio, "add", kind="xsec", at=at["cell"][:2])
    edit(studio, "add", 422, kind="xsec", at=at["cell"][:2])


def test_an_inset_is_drawn_in_a_map(studio):
    pid = studio.figure["panels"][0]["id"]
    box = dict(preview(studio)["boxes"])[pid]
    start, end = ([box[0] + u * (box[1] - box[0]), box[2] + v * (box[3] - box[2])] for u, v in ((0.2, 0.2), (0.4, 0.4)))
    edit(studio, "inset", 422, panel=pid, start=start, end=start)
    edit(studio, "inset", panel=pid, start=start, end=end)
    iid = -studio.figure["pick"]
    ins, = file(studio)["panels"][0]["insets"]
    assert ins["id"] == iid and ins["loc"] == "lower right"  # (away from what it shows)
    assert -iid in dict(preview(studio)["boxes"])
    assert inspect(studio, f"inset:{pid}:{iid}", tool="layers")["own_layers"] is False
    edit(studio, "inset_do", panel=pid, inset=iid, how="own")
    assert inspect(studio, f"inset:{pid}:{iid}", tool="layers")["groups"]
    edit(studio, "inset_do", panel=pid, inset=iid, how="remove")
    assert not file(studio)["panels"][0]["insets"]


def test_a_smaller_grid_sets_panels_aside(studio):
    n = len(studio.figure["panels"])
    edit(studio, "set", at=dict(level="figure"), row="grid.rows", value=1)
    assert studio.figure["aside"] == n - len(studio.figure["panels"]) > 0
    edit(studio, "aside", how="back")
    assert len(studio.figure["panels"]) == n and not studio.figure["aside"]


@pytest.mark.parametrize("rows, cols", [(3, 3), (3, 2), (4, 4)])
def test_a_grid_of_any_size(studio, rows, cols):
    new(studio, *(("plan", [r, c, 1, 1]) for r in range(rows) for c in range(cols)))
    assert list(cells(studio).values()) == [[r, c, 1, 1] for r in range(rows) for c in range(cols)]
    assert len(preview(studio)["boxes"]) == rows * cols


def test_layouts_refused(studio):
    before = file(studio)
    for panels in ([("plan", [0, 0, 1, 2]), ("plan", [0, 1, 1, 1])], [("plan", [0, 0, 0, 1])], [("nope", [0, 0, 1, 1])],
                   [("plan", [0, 12, 1, 1])], []):
        what = dict(layout=dict(panels=[dict(kind=k, cell=c) for k, c in panels]))
        assert studio.post("/api/studio/open", json=what).status_code == 422
    assert file(studio) == before


def test_styles_and_what_moves_with_time(studio, tmp_path, monkeypatch):
    from atmo3d.figures.spec import templates
    monkeypatch.setattr(templates, "styles_dir", lambda: str(tmp_path))
    edit(studio, "style", how="preset", name="talk")
    assert file(studio)["style"]["font"]["size"] == 14.0
    edit(studio, "style", how="keep", name="Talk mine")
    assert studio.figure["styles"] == ["Talk mine"]
    edit(studio, "style", 422, how="keep", name="Talk mine")
    edit(studio, "style", how="keep", name="Talk mine", replace=True)
    edit(studio, "style", how="preset", name="default")
    edit(studio, "style", how="own", name="Talk mine")
    assert file(studio)["style"]["font"]["size"] == 14.0
    edit(studio, "style", 422, how="own", name="../../config")

    # Parcels drawn in the figure can be followed; the storm stays the choice until then.
    kind = dict(level="kind", kind="plan")
    ids = dict(name="mine", rule=None, ids=[1, 2, 3])
    doc = file(studio)
    doc["layers"]["parc"] = dict(type="parcels", on=False, **ids)
    for p in doc["panels"]:
        p["layers"].append(dict(ref="parc", over={}))
    studio.figure = studio.post("/api/studio/open", json=dict(doc=doc)).json()
    row, = [r for (_, i), (_, r) in rows(inspect(studio, "kind:plan", tool="layout")).items() if i == "look.centre"]
    assert [o[0] for o in row["options"]] == ["The tracked storm", "Parcels: mine"] and not row["own"]
    edit(studio, "set", at=kind, row="look.centre", value=ids)
    assert file(studio)["kinds"]["plan"]["centre"] == ids
    edit(studio, "set", 422, at=kind, row="look.centre", value=dict(ids, ids=[9]))
