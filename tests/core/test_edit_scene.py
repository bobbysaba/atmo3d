"""3D scenes, annotations and placing by clicks: the document's scene settings at each scope, what
panels going or being copied does to annotations, and the sums of placing."""
import pytest

from atmo3d.figures import click as C, draw as figdraw
from atmo3d.figures.edit import docedit as de, filling


def doc_of(*panels, **more):
    return dict(version=3, size=[6.0, 3.0], grid=dict(rows=1, cols=max(len(panels), 1)), style={},
                kinds={}, runs=[dict(id="r0", path="/x/one", t0_min=0.0, label="a")], sections={},
                layers={}, panels=list(panels), annotations=[], **more)


def panel(pid, kind="scene", c=0):
    return dict(id=pid, kind=kind, cell=[0, c, 1, 1], run="r0", time_s=600.0, title="", layers=[])


# ------------------------------------------------------------------ a scene's settings
def test_the_only_scenes_settings_are_the_kinds():
    doc = doc_of(panel(0))
    de.write_scene(doc, 0, "exag", 3.0)
    assert doc["kinds"]["scene"]["scene3d"]["exag"] == 3.0
    assert "opts" not in doc["panels"][0]
    assert de.scene_block(doc, 0)["exag"] == 3.0


def test_with_two_scenes_a_panels_settings_are_its_own_and_can_be_taken_back():
    doc = doc_of(panel(0), panel(1, c=1))
    de.write_scene(doc, None, "exag", 3.0)
    de.write_scene(doc, 1, "exag", 5.0)
    assert doc["panels"][1]["opts"]["scene3d"] == dict(exag=5.0)
    assert (de.scene_block(doc, 0)["exag"], de.scene_block(doc, 1)["exag"]) == (3.0, 5.0)
    de.write_scene(doc, None, "exag", 4.0)
    assert (de.scene_block(doc, 0)["exag"], de.scene_block(doc, 1)["exag"]) == (4.0, 5.0)
    de.scene_take_back(doc, 1, "exag")
    assert "opts" not in doc["panels"][1] and de.scene_block(doc, 1)["exag"] == 4.0


def test_a_lone_scene_that_holds_a_setting_keeps_writing_it():
    doc = doc_of(panel(0))
    doc["panels"][0]["opts"] = dict(scene3d=dict(exag=5.0))
    de.write_scene(doc, 0, "exag", 6.0)
    assert doc["panels"][0]["opts"]["scene3d"]["exag"] == 6.0
    assert "exag" not in de.scene_kind_block(doc)


def test_a_panels_own_scene_settings_reach_its_view():
    doc = doc_of(panel(0), panel(1, c=1))
    doc["kinds"]["scene"] = dict(scene3d=dict(exag=3.0, ztop=10.0))
    de.write_scene(doc, 1, "exag", 5.0)
    res = figdraw.resolve(doc)
    views = {q["id"]: figdraw.panel_view(res, q)["scene3d"] for q in res["panels"]}
    assert (views[0]["exag"], views[1]["exag"]) == (3.0, 5.0)
    assert views[1]["ztop"] == 10.0


# ------------------------------------------------------------------ annotations and panels
def test_a_removed_panels_annotations_go_with_it():
    doc = doc_of(panel(0), panel(1, c=1))
    doc["annotations"] = [dict(kind="text", panel=0), dict(kind="text", panel=[0, 1]),
                          dict(kind="text", panel=-1), dict(kind="text", panel=1)]
    de.remove_panel(doc, 0)
    assert [a["panel"] for a in doc["annotations"]] == [1, -1, 1]


def test_a_removed_panels_annotation_does_not_land_on_the_next_panel_with_its_id():
    doc = doc_of(panel(0), panel(1, c=1))
    doc["annotations"] = [dict(kind="text", panel=1)]
    de.remove_panel(doc, 1)
    p = de.add_panel(doc, "scene", (0, 1))
    assert p["id"] == 1 and doc["annotations"] == []


def test_fill_drops_the_annotations_of_the_panels_left_over():
    doc = doc_of(panel(0, "plan"), panel(1, "plan", c=1))
    doc["annotations"] = [dict(kind="text", panel=1), dict(kind="text", panel=0)]
    filling.fill_panels(doc, 1, 1)
    assert [a["panel"] for a in doc["annotations"]] == [0]


def test_a_copied_panel_has_its_annotations_too():
    doc = doc_of(panel(0), panel(1, c=1))
    doc["annotations"] = [dict(kind="text", panel=0), dict(kind="text", panel=-1),
                          dict(kind="text", panel=1)]
    new = de.copy_panel(doc, 0, (1, 0))
    assert [a["panel"] for a in doc["annotations"]] == [[0, new["id"]], -1, 1]


@pytest.mark.parametrize("kind", ["text", "marker", "arrow", "line", "vline", "hline", "box",
                                  "circle", "legend"])
def test_a_new_annotation_in_axis_units_or_fractions(kind):
    a = de.new_annotation(kind, 3, ((0.0, 10.0), (-5.0, 5.0)))
    assert (a["panel"], a["coords"], a["x"], a["y"]) == (3, "data", 5.0, 0.0)
    assert a["x2"] == 6.5 and a["r"] == 1.5
    b = de.new_annotation(kind, -1)
    assert (b["coords"], b["x"], b["y"], b["x2"]) == ("axes", 0.5, 0.5, 0.65)


# ------------------------------------------------------------------ placing: the sums
def box(xlim=(0.0, 10.0), ylim=(0.0, 20.0)):
    return (0.1, 0.5, 0.2, 0.8, xlim, ylim, None)


def test_a_point_of_the_preview_is_a_panel_and_fractions_of_it():
    hit = C.locate({7: box()}, 0.3, 0.5)
    assert hit[0] == 7 and hit[2:] == pytest.approx((0.5, 0.5))
    assert C.locate({7: box()}, 0.7, 0.5) is None


def test_a_drag_ends_where_it_went_with_the_image_upside_down():
    u, w = C.dragged_to(box(), 0.5, 0.5, (0.3, 0.5), (0.4, 0.2))
    assert (u, w) == pytest.approx((0.75, 1.0))


def test_moving_an_annotation():
    b = box()
    a = dict(kind="text", panel=7, x=5.0, y=10.0)
    assert C.moved_annotation(a, b, (0.5, 0.5), (0.6, 0.7), "all") == dict(x=6.0, y=14.0)


def test_axes_of_small_values_keep_digits_enough_to_place_on():
    assert C.axis_digits((-20.0, 20.0)) == 2
    assert C.axis_digits((0.0, 1.0)) == 3
    assert C.axis_digits((-0.1, 0.1)) == 4
    assert C.axis_digits((1.0, 1.0)) == 2


def test_section_clicks_go_to_the_panels_ab_section_or_the_first_or_the_only_or_a_new_one():
    doc = doc_of(panel(0, "plan"))
    doc["sections"] = dict(s0=dict(orient="x"))
    assert de.place_section(doc, 0, (1, 2), (3, 4)) == "s0"  # (the only one)
    assert doc["sections"]["s0"]["orient"] == "ab" and doc["sections"]["s0"]["b"] == [3.0, 4.0]
    doc["sections"] = dict(s0=dict(orient="x"), s1=dict(orient="ab"), s2=dict(orient="ab"))
    doc["panels"][0]["section"] = "s0"
    assert de.place_section(doc, 0, (1, 2), (3, 4)) == "s1"  # (the first A-B)
    assert doc["sections"]["s0"]["orient"] == "x" and doc["panels"][0]["section"] == "s1"
    doc["panels"][0]["section"] = "s2"
    assert de.place_section(doc, 0, (5, 6), (7, 8)) == "s2"  # (its own)
    doc["sections"] = dict(s0=dict(orient="x"), s1=dict(orient="y"))
    new = de.place_section(doc, 0, (1, 2), (3, 4))
    assert new not in ("s0", "s1") and doc["sections"][new]["orient"] == "ab"
    assert doc["sections"]["s0"]["orient"] == "x"


def test_the_area_dragged_is_the_kinds():
    doc = doc_of(panel(0, "plan"))
    doc["kinds"]["plan"] = dict(domain=dict(mode="full", half=20.0))
    de.set_area(doc, [1.234, 5.0, -2.0, 2.0])
    assert doc["kinds"]["plan"]["domain"] == dict(mode="box", half=20.0,
                                                  box=[1.23, 5.0, -2.0, 2.0])
