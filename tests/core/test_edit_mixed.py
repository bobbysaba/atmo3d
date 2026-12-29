"""Panels of several kinds on one grid, and cell spans: the grid's shape and shares, where a
panel sits, a kind new to a figure, what a sounding edit reaches, time zero with soundings, a
shared layer other kinds draw."""
import copy

import pytest

from atmo3d.figures import draw as figdraw
from atmo3d.figures.kinds import KINDS
from atmo3d.figures.edit import docedit as de, nodes


def sounding(run="r0", t=600.0):
    return dict(type="sounding", run=run, time_s=t, label="", color="",
                where=dict(kind="trk", x=0.0, y=0.0, avg=0.0))


def mixed():
    """Two plan views and a sounding panel of two soundings, in one row."""
    return dict(
        version=3, size=[9.0, 3.0], grid=dict(rows=1, cols=3),
        style=dict(letters=dict(on=True, auto=True, loc="lower left")), sections={},
        kinds=dict(plan=dict(axes=dict(xlabel="x", ylabel="y", ticklabels="outer", xstep=10.0)),
                   sounding=dict(axes=dict(xlabel="T", ylabel="p"), skewt=dict(layout="inset"))),
        runs=[dict(id="r0", path="/x/one"), dict(id="r1", path="/x/two")],
        layers=dict(l0=dict(type="fill", on=True, field="dbz", z=1.0)),
        panels=[
            dict(id=0, kind="plan", cell=[0, 0, 1, 1], run="r0", time_s=600.0, title="",
                 layers=[dict(ref="l0", over={})]),
            dict(id=1, kind="plan", cell=[0, 1, 1, 1], run="r0", time_s=1200.0, title="",
                 layers=[dict(ref="l0", over={})]),
            dict(id=2, kind="sounding", cell=[0, 2, 1, 1], run=None, time_s=None, title="",
                 layers=[sounding(), sounding("r1")])])


def panel(doc, pid):
    return de.panel_by_id(doc, pid)


# ------------------------------------------------------------------ the grid
def test_a_grid_grows_and_shrinks_past_a_panel():
    doc = mixed()
    assert de.set_grid(doc, 2, 3) is None
    assert de.free_cells(doc) == [(1, 0), (1, 1), (1, 2)]
    said = de.set_grid(doc, 2, 2)  # (c moves into the free row, it isn't refused)
    assert "free cell" in said and doc["grid"]["cols"] == 2
    assert len(doc["panels"]) == 3 and not doc.get(de.OFF_GRID)


def test_panels_with_no_room_are_set_aside_and_come_back():
    doc = mixed()
    n = len(doc["panels"])
    ids = {p["id"] for p in doc["panels"]}
    said = de.set_grid(doc, 1, 1)
    assert "set aside" in said and len(doc["panels"]) == 1 and len(doc[de.OFF_GRID]) == n - 1
    assert de.next_panel_id(doc) > max(ids)  # (no new panel takes the id of one set aside)
    said = de.set_grid(doc, 1, n)
    assert "Back on the grid" in said and de.OFF_GRID not in doc
    assert {p["id"] for p in doc["panels"]} == ids
    assert len({tuple(p["cell"][:2]) for p in doc["panels"]}) == n


def test_a_lone_panel_past_a_smaller_grid_moves_into_it():
    doc = mixed()
    doc["panels"] = doc["panels"][-1:]
    r, c = de.grid_shape(doc)
    doc["panels"][0]["cell"] = [r - 1, c - 1, 1, 1]
    de.set_grid(doc, 1, 1)
    assert doc["panels"][0]["cell"] == [0, 0, 1, 1] and de.OFF_GRID not in doc


def test_a_panel_over_the_new_edge_is_cut_to_it():
    doc = mixed()
    doc["panels"] = doc["panels"][:1]
    de.set_grid(doc, 2, 3)
    doc["panels"][0]["cell"] = [0, 0, 2, 3]
    de.set_grid(doc, 1, 2)
    assert doc["panels"][0]["cell"] == [0, 0, 1, 2]


def test_panels_set_aside_can_be_brought_back_or_removed():
    doc = mixed()
    n = len(doc["panels"])
    de.set_grid(doc, 1, 1)
    de.bring_back(doc)
    assert len(doc["panels"]) == n and de.OFF_GRID not in doc
    de.set_grid(doc, 1, 1)
    de.forget_aside(doc)
    assert len(doc["panels"]) == 1 and de.OFF_GRID not in doc


def test_shares_are_checked_and_follow_the_grid():
    doc = mixed()
    assert de.set_shares(doc, "widths", [2.0, 1.0, 1.0]) is None
    assert "needs 3" in de.set_shares(doc, "widths", [2.0, 1.0])
    assert "above 0" in de.set_shares(doc, "widths", [2.0, 0.0, 1.0])
    assert "needs 1" in de.set_shares(doc, "heights", [1.0, 1.0])
    de.set_grid(doc, 1, 4)
    assert doc["grid"]["widths"] == [2.0, 1.0, 1.0, pytest.approx(4.0 / 3.0)]
    de.set_shares(doc, "widths", [])
    assert "widths" not in doc["grid"]
    assert figdraw.resolve(doc)["blocks"] == [dict(rows=1, cols=4)]


def test_the_next_cell_is_free_or_grows_the_grid():
    doc = mixed()
    assert de.next_cell(doc) == (0, 3) and doc["grid"]["cols"] == 4  # (one row: another column)
    de.set_grid(doc, 2, 4)
    assert de.next_cell(doc) == (0, 3)
    assert de.next_cell(doc, "row") == (2, 0) and doc["grid"]["rows"] == 3
    assert de.next_cell(doc, "col") == (0, 4) and doc["grid"]["cols"] == 5


# ------------------------------------------------------------------ where a panel sits
def test_a_panel_spans_cells_unless_another_is_there():
    doc = mixed()
    de.set_grid(doc, 2, 3)
    assert de.place_panel(doc, 2, [0, 2, 2, 1]) is None
    assert panel(doc, 2)["cell"] == [0, 2, 2, 1]
    assert de.free_cells(doc) == [(1, 0), (1, 1)]
    assert "b is there" in de.place_problem(doc, 0, [0, 0, 1, 2])
    assert "off the grid" in de.place_problem(doc, 0, [0, 0, 3, 1])
    assert panel(doc, 0)["cell"] == [0, 0, 1, 1]


def test_a_panel_of_the_same_shape_swaps_places_and_letters_follow():
    doc = mixed()
    assert de.place_panel(doc, 0, [0, 2, 1, 1]) is None
    assert panel(doc, 0)["cell"] == [0, 2, 1, 1] and panel(doc, 2)["cell"] == [0, 0, 1, 1]
    assert nodes.letters(doc) == {2: "a", 1: "b", 0: "c"}


def test_moving_a_panel_ends_letters_a_conversion_held():
    doc = mixed()
    panel(doc, 1)["letter"] = 5
    de.place_panel(doc, 2, [0, 2, 1, 1])
    assert "letter" not in panel(doc, 1)


def test_copy_and_remove_any_kind():
    doc = mixed()
    new = de.copy_panel(doc, 2, de.next_cell(doc))
    assert new["id"] == 3 and new["cell"] == [0, 3, 1, 1] and new["layers"] == panel(doc, 2)["layers"]
    new["layers"][0]["time_s"] = 1.0
    assert panel(doc, 2)["layers"][0]["time_s"] == 600.0
    de.remove_panel(doc, 3)
    assert [p["id"] for p in doc["panels"]] == [0, 1, 2]
    for pid in (1, 2):
        de.remove_panel(doc, pid)
    assert doc["style"]["letters"]["on"] is False  # (one panel, and letters following the count)


# ------------------------------------------------------------------ a kind new to a figure
def test_a_new_kind_takes_its_settings_and_the_look_of_the_axes_there():
    doc = mixed()
    del doc["kinds"]["sounding"]
    doc["kinds"]["plan"]["axes"]["minor"] = True
    de.seed_kind(doc, "sounding", dict(axes=dict(ticks=True), skewt=dict(layout="side")),
                 KINDS["sounding"].labels)
    k = doc["kinds"]["sounding"]
    assert k["skewt"] == dict(layout="side") and k["axes"]["minor"] is True
    assert k["axes"]["ylabel"] == "pressure (hPa)" and "xstep" not in k["axes"]
    was = copy.deepcopy(k)
    de.seed_kind(doc, "sounding", dict(skewt=dict(layout="hodo")), ("", ""))
    assert doc["kinds"]["sounding"] == was  # (already there: as it is)


def test_a_new_panels_labels_go_where_its_kind_has_them_unless_moved_by_hand():
    every = {KINDS["plan"], KINDS["sounding"]}
    doc = mixed()
    p = dict()
    de.label_places(doc, p, KINDS["sounding"], every)
    assert p["opts"]["letters"] == dict(loc="above left")
    doc["style"]["letters"]["loc"] = "upper right"
    p = dict()
    de.label_places(doc, p, KINDS["sounding"], every)
    assert "letters" not in p["opts"]


def test_the_first_plan_view_of_a_figure_gets_layers_and_a_section():
    doc = mixed()
    doc.update(layers={}, panels=[p for p in doc["panels"] if p["kind"] == "sounding"])
    p = de.plan_panel(doc, (0, 0), "r0", 60.0, [dict(type="fill", field="dbz")], dict(orient="x"))
    assert p["layers"] == [dict(ref="l0", over={})] and doc["layers"]["l0"]["field"] == "dbz"
    assert p["section"] == "s0" and doc["sections"]["s0"] == dict(orient="x")
    assert (p["run"], p["time_s"]) == ("r0", 60.0)


def test_another_plan_view_is_like_the_last():
    doc = mixed()
    panel(doc, 1)["title"] = "b"
    p = de.plan_panel(doc, de.next_cell(doc), "r1", 5.0)
    assert (p["run"], p["time_s"], p["title"]) == ("r0", 1200.0, "")
    assert p["layers"] == [dict(ref="l0", over={})]


# ------------------------------------------------------------------ soundings
def test_a_sounding_moves_to_another_panel():
    doc = mixed()
    new = de.copy_panel(doc, 2, de.next_cell(doc))
    de.move_entry(doc, 2, 1, new["id"])
    assert [x["run"] for x in panel(doc, 2)["layers"]] == ["r0"]
    assert [x["run"] for x in new["layers"]] == ["r0", "r1", "r1"]


def test_a_soundings_name_says_where_and_when():
    assert nodes.layer_name(sounding()) == "Sounding · storm · 10 min"
    assert nodes.layer_name(dict(sounding(), label="Inflow")) == "Sounding · Inflow · 10 min"


def test_time_zero_moves_soundings_measured_from_the_first():
    doc = mixed()
    de.set_t0(doc, "r1", 10.0)
    assert [x["time_s"] for x in panel(doc, 2)["layers"]] == [600.0, 1200.0]
    assert panel(doc, 0)["time_s"] == 600.0  # (the panels' list: all of r0)
    doc = mixed()
    de.set_t0(doc, "r0", 5.0)
    assert [x["time_s"] for x in panel(doc, 2)["layers"]] == [600.0, 300.0]


def test_time_zero_moves_soundings_of_a_run_by_output_number_not_at_all():
    doc = mixed()
    doc["runs"][1]["outputs_s"] = [0.0, 300.0]
    de.set_t0(doc, "r1", 10.0)
    assert [x["time_s"] for x in panel(doc, 2)["layers"]] == [600.0, 600.0]


def test_a_soundings_automatic_size_follows_layout_grid_and_table():
    doc = mixed()
    assert de.sounding_size(doc) is None  # (other kinds are there)
    doc["panels"] = [panel(doc, 2)]
    de.place_panel(doc, 2, [0, 0, 1, 1])
    de.set_grid(doc, 1, 2)
    assert de.sounding_size(doc) == (10.5, 5.0)
    doc["kinds"]["sounding"]["skewt"]["layout"] = "side"
    assert de.sounding_size(doc) == (16.9, 5.0)
    doc["kinds"]["sounding"]["skewt"]["table"] = ["cape"]
    assert de.sounding_size(doc) == (16.9, pytest.approx(5.95))


# ------------------------------------------------------------------ a layer of several kinds
def test_a_kind_can_keep_a_layer_apart():
    doc = mixed()
    doc["panels"].append(dict(id=3, kind="xsec", cell=[0, 2, 1, 1], run="r0", time_s=1.0,
                              layers=[dict(ref="l0", over=dict(vmax=9.0))]))
    assert [p["id"] for p in de.other_kinds_with(doc, "plan", "l0")] == [3]
    panel(doc, 1)["layers"][0]["over"] = dict(vmin=2.0)
    new = de.split_shared(doc, "plan", "l0")
    assert panel(doc, 3)["layers"] == [dict(ref="l0", over=dict(vmax=9.0))]
    assert panel(doc, 1)["layers"] == [dict(ref=new, over=dict(vmin=2.0))]
    assert de.other_kinds_with(doc, "plan", new) == []
    de.write_shared(doc, new, dict(vmax=70.0))
    assert "vmax" not in doc["layers"]["l0"]
