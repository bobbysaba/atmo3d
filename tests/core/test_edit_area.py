"""A plan view's own area, in the document and in the drawing."""
from atmo3d.figures import draw as figdraw, spec as fg
from atmo3d.figures.schema.where import Where
from atmo3d.figures.edit import docedit as de


def doc_of(*panels):
    return dict(version=3, size=[6.0, 3.0], grid=dict(rows=1, cols=max(len(panels), 1)), style={},
                kinds=dict(plan=dict(domain=dict(mode="storm", half=12.5, box=None), coords="grid")),
                runs=[dict(id="r0", path="/x/one", t0_min=0.0, label="a")], sections={}, layers={},
                panels=list(panels), annotations=[])


def panel(pid, c=0, kind="plan", **more):
    return dict(id=pid, kind=kind, cell=[0, c, 1, 1], run="r0", time_s=600.0, title="", layers=[],
                **more)


def test_the_area_dragged_goes_to_the_panel_and_keeps_the_kinds():
    doc = doc_of(panel(0), panel(1, 1))
    de.set_area(doc, [1.234, 5.0, -2.0, 2.0], pid=1)
    assert doc["panels"][1]["opts"]["domain"] == dict(mode="box", box=[1.23, 5.0, -2.0, 2.0])
    assert doc["kinds"]["plan"]["domain"]["mode"] == "storm"
    assert "opts" not in doc["panels"][0]


def test_a_panels_area_reaches_its_view_over_the_kinds():
    doc = doc_of(panel(0), panel(1, 1, opts=dict(domain=dict(mode="box", box=[0, 4, 0, 2]),
                                                 coords="storm")))
    res = figdraw.resolve(doc)
    views = {q["id"]: figdraw.panel_view(res, q) for q in res["panels"]}
    assert views[0]["domain"]["mode"] == "storm" and views[0]["coords"] == "grid"
    assert views[1]["domain"] == dict(mode="box", half=12.5, box=[0, 4, 0, 2])
    assert views[1]["coords"] == "storm"
    assert fg.one_panel(doc, 1)["domain"]["box"] == [0, 4, 0, 2]
    assert fg.one_panel(doc, 0)["domain"]["mode"] == "storm"


def test_a_panels_own_half_width_alone_leaves_the_rest_to_the_kind():
    doc = doc_of(panel(0, opts=dict(domain=dict(half=5.0))))
    res = figdraw.resolve(doc)
    dom = figdraw.panel_view(res, res["panels"][0])["domain"]
    assert dom == dict(mode="storm", half=5.0, box=None)


def test_a_panels_area_with_coords_is_read_written_and_taken_back():
    from atmo3d.figures import schema as S
    from atmo3d.figures.schema import where as W
    from atmo3d.figures.schema.where import Where
    doc = doc_of(panel(0), panel(1, 1))
    at, other = Where("panel", "plan", 1), Where("panel", "plan", 0)
    mode, coords = S.row("look.domain.mode"), S.row("look.coords")
    assert W.value(doc, mode, at) == "storm"
    W.write(doc, mode, at, "full")
    W.write(doc, coords, at, "storm")
    assert doc["panels"][1]["opts"] == dict(domain=dict(mode="full"), coords="storm")
    assert W.value(doc, mode, at) == "full" and W.value(doc, mode, other) == "storm"
    assert W.own(doc, mode, at) and W.own(doc, coords, at) and not W.own(doc, mode, other)
    W.take_back(doc, coords, at)
    assert W.own(doc, mode, at) and not W.own(doc, coords, at)
    W.take_back(doc, mode, at)
    assert "opts" not in doc["panels"][1]


def test_only_plan_views_have_the_new_area():
    from atmo3d.figures import schema as S
    assert "look.domain.mode" in {r.key for r in S.rows_of("Area", ["plan"], level="panel")}
    assert {r.key for r in S.rows_of("Height and x axis", ["xsec"], level="panel")} == \
        {"look.xsec.ztop", "look.xsec.coords"}
    assert {r.key for r in S.rows_of("Area", ["xsec"], level="panel")} == {"look.centre"}
    for kind in ("sounding", "th", "line", "dist", "profile", "joint", "azim", "table",
                 "scene"):
        assert not S.rows_of("Area", [kind], level="panel"), kind


def test_copying_a_panel_keeps_its_area():
    doc = doc_of(panel(0, opts=dict(domain=dict(mode="box", box=[0, 4, 0, 2]))))
    doc["grid"]["cols"] = 2
    new = de.copy_panel(doc, 0, (0, 1))
    assert new["opts"]["domain"]["box"] == [0, 4, 0, 2]
    new["opts"]["domain"]["box"][0] = 1
    assert doc["panels"][0]["opts"]["domain"]["box"][0] == 0
