"""Plan views: what a shared edit and a panel's edit reach, overrides, moving layers, a panel's
height, time zero, filling panels, titles and the look settings."""
from atmo3d.figures import draw as figdraw
from atmo3d.figures.schema.where import Where
from atmo3d.figures.edit import docedit as de, filling


def small():
    """Three plan views over a shared fill and contours: b's fill differs, c has its own
    shading."""
    fill = dict(type="fill", on=True, field="dbz", mode="height", z=1.0, vmin=0.0, vmax=60.0)
    cont = dict(type="contour", on=True, field="w", mode="height", z=3.0, levels="5, 10")
    return dict(
        version=3, size=[8.0, 3.0], grid=dict(rows=1, cols=3), style={}, kinds={}, sections={},
        runs=[dict(id="r0", path="/x/one"), dict(id="r1", path="/x/two", t0_min=0.0)],
        layers={"l0": fill, "l1": cont},
        panels=[
            dict(id=0, kind="plan", cell=[0, 0, 1, 1], run="r0", time_s=600.0, title="",
                 layers=[dict(ref="l0", over={}), dict(ref="l1", over={})]),
            dict(id=1, kind="plan", cell=[0, 1, 1, 1], run="r0", time_s=1200.0, title="",
                 layers=[dict(ref="l0", over=dict(vmax=40.0)), dict(ref="l1", over={})]),
            dict(id=2, kind="plan", cell=[0, 2, 1, 1], run="r0", time_s=1800.0, title="",
                 layers=[dict(ref="l0", over={}), dict(type="shade", on=True, field="w", z=2.0),
                         dict(ref="l1", over={})])])


def panel(doc, pid):
    return de.panel_by_id(doc, pid)


def drawn(doc, pid):
    return [lay for _, lay in figdraw.panel_layers(doc, panel(doc, pid))]


# ------------------------------------------------------------------ what an edit reaches
def test_a_shared_edit_skips_what_a_panel_set():
    doc = small()
    de.write_shared(doc, "l0", dict(vmax=70.0, vmin=5.0))
    assert drawn(doc, 0)[0]["vmax"] == 70.0
    assert drawn(doc, 1)[0]["vmax"] == 40.0 and drawn(doc, 1)[0]["vmin"] == 5.0


def test_a_panel_edit_stays_in_the_panel_and_a_value_back_at_the_shared_one_goes():
    doc = small()
    de.write_panel(doc, panel(doc, 0), 0, dict(vmin=2.0))
    assert panel(doc, 0)["layers"][0]["over"] == dict(vmin=2.0)
    assert doc["layers"]["l0"]["vmin"] == 0.0 and drawn(doc, 2)[0]["vmin"] == 0.0
    de.write_panel(doc, panel(doc, 0), 0, dict(vmin=0.0))
    assert panel(doc, 0)["layers"][0]["over"] == {}


def test_a_panel_can_say_a_shared_key_is_gone():
    doc = small()
    doc["layers"]["l0"]["minus"] = dict(run="r1")
    de.write_panel(doc, panel(doc, 0), 0, dict(minus=de.MISSING))
    assert panel(doc, 0)["layers"][0]["over"] == dict(minus=None)
    assert drawn(doc, 0)[0]["minus"] is None and drawn(doc, 1)[0]["minus"] == dict(run="r1")


def test_a_panels_own_layer_is_edited_as_it_is():
    doc = small()
    de.write_panel(doc, panel(doc, 2), 1, dict(z=4.0, lw=de.MISSING))
    assert panel(doc, 2)["layers"][1]["z"] == 4.0


def test_clear_one_override_or_all():
    doc = small()
    de.write_panel(doc, panel(doc, 1), 0, dict(vmin=3.0))
    de.clear_over(doc, panel(doc, 1), 0, "vmin")
    assert panel(doc, 1)["layers"][0]["over"] == dict(vmax=40.0)
    de.clear_over(doc, panel(doc, 1), 0)
    assert panel(doc, 1)["layers"][0]["over"] == {}


def test_what_differs_leaves_out_a_panels_height_and_whether_it_draws_it():
    doc = small()
    assert de.differing(doc, "l0", "plan") == {1: ["vmax"]}
    de.set_height(doc, panel(doc, 2), 6.0)
    de.in_panel(doc, panel(doc, 0), "l0", False)
    assert de.differing(doc, "l0", "plan") == {1: ["vmax"]}


def test_all_as_shared_keeps_which_panels_draw_it_and_their_heights():
    doc = small()
    de.set_height(doc, panel(doc, 2), 6.0)
    de.in_panel(doc, panel(doc, 0), "l0", False)
    de.clear_shared_over(doc, "l0", "plan")
    assert panel(doc, 0)["layers"][0]["over"] == dict(on=False)
    assert panel(doc, 1)["layers"][0]["over"] == {}
    assert drawn(doc, 2)[0]["z"] == 6.0


# ------------------------------------------------------------------ shared layers
def test_add_copy_remove_shared():
    doc = small()
    lid = de.add_shared(doc, "plan", dict(type="vectors", on=True, z=0.0))
    assert all(panel(doc, i)["layers"][-1] == dict(ref=lid, over={}) for i in (0, 1, 2))
    new = de.copy_shared(doc, "plan", "l0")
    assert list(doc["layers"])[:2] == ["l0", new]
    assert panel(doc, 1)["layers"][1] == dict(ref=new, over=dict(vmax=40.0))  # (what differed)
    de.remove_shared(doc, "plan", new)
    assert new not in doc["layers"] and len(panel(doc, 1)["layers"]) == 3


def test_a_layer_other_kinds_draw_stays_when_plan_views_drop_it():
    doc = small()
    doc["panels"].append(dict(id=3, kind="xsec", cell=[0, 2, 1, 1], layers=[dict(ref="l1")]))
    de.remove_shared(doc, "plan", "l1")
    assert "l1" in doc["layers"] and not any(
        x.get("ref") == "l1" for x in panel(doc, 0)["layers"])


def test_moving_a_shared_layer_leaves_a_panels_own_in_its_place():
    doc = small()
    de.move_shared(doc, "plan", "l1", -1)
    assert list(doc["layers"]) == ["l1", "l0"]
    assert [x.get("ref") for x in panel(doc, 0)["layers"]] == ["l1", "l0"]
    assert [x.get("ref", x.get("type")) for x in panel(doc, 2)["layers"]] == ["l1", "shade", "l0"]
    assert panel(doc, 1)["layers"][1]["over"] == dict(vmax=40.0)  # (goes with its layer)
    de.move_shared(doc, "plan", "l1", -1)  # (already first)
    assert list(doc["layers"]) == ["l1", "l0"]


def test_in_panels_turns_a_layer_off_keeping_what_differs_and_adds_it_where_it_was_not():
    doc = small()
    de.in_panel(doc, panel(doc, 1), "l0", False)
    assert panel(doc, 1)["layers"][0]["over"] == dict(vmax=40.0, on=False)
    assert not de.draws(doc, panel(doc, 1), "l0") and de.draws(doc, panel(doc, 0), "l0")
    de.in_panel(doc, panel(doc, 1), "l0", True)
    assert panel(doc, 1)["layers"][0]["over"] == dict(vmax=40.0)
    panel(doc, 0)["layers"] = [dict(ref="l1", over={})]
    de.in_panel(doc, panel(doc, 0), "l0", True)
    assert [x["ref"] for x in panel(doc, 0)["layers"]] == ["l1", "l0"]


def test_a_shared_layer_that_is_off_stays_off_in_panels_not_told_otherwise():
    doc = small()
    doc["layers"]["l1"]["on"] = False
    assert not de.draws(doc, panel(doc, 0), "l1")
    de.in_panel(doc, panel(doc, 0), "l1", True)
    assert panel(doc, 0)["layers"][1]["over"]["on"] is True


# ------------------------------------------------------------------ layers of a panel
def test_a_panels_layers_copy_move_remove_alone():
    doc = small()
    de.copy_in_panel(doc, panel(doc, 1), 0)
    assert panel(doc, 1)["layers"][1]["vmax"] == 40.0 and "ref" not in panel(doc, 1)["layers"][1]
    assert len(panel(doc, 0)["layers"]) == 2
    assert de.move_in_panel(doc, panel(doc, 1), 1, 1) == 2
    assert panel(doc, 1)["layers"][1]["ref"] == "l1"
    de.remove_in_panel(doc, panel(doc, 1), 0)
    assert "l0" in doc["layers"]  # (others draw it)
    de.remove_in_panel(doc, panel(doc, 0), 0)
    de.remove_in_panel(doc, panel(doc, 2), 0)
    assert "l0" not in doc["layers"]  # (the last that drew it)


def test_runs_go_to_a_card_by_place_and_back_by_id():
    doc = small()
    lay = dict(type="fill", run="r1", minus=dict(run="r0"), ens=dict(runs=["r1", "r0"]))
    card = de.to_card(doc, lay)
    assert (card["run"], card["minus"]["run"], card["ens"]["runs"]) == (1, 0, [1, 0])
    assert de.from_card(doc, card) == lay
    assert de.from_card(doc, dict(run=9))["run"] == "gone"


# ------------------------------------------------------------------ a panel's height
def test_a_panels_height_reaches_its_layers_at_a_height():
    doc = small()
    doc["layers"]["l1"]["z_fixed"] = True
    de.set_height(doc, panel(doc, 0), 6.0)
    assert panel(doc, 0)["z"] == 6.0
    assert drawn(doc, 0)[0]["z"] == 6.0 and drawn(doc, 0)[1]["z"] == 3.0  # (its own height)
    assert drawn(doc, 1)[0]["z"] == 1.0
    de.set_height(doc, panel(doc, 0), None)
    assert "z" not in panel(doc, 0) and panel(doc, 0)["layers"][0]["over"] == {}


def test_a_model_level_makes_its_layers_read_that_level():
    doc = small()
    de.set_height(doc, panel(doc, 0), 7.0, "level")
    assert drawn(doc, 0)[0]["mode"] == "level" and drawn(doc, 0)[0]["z"] == 7.0
    de.set_height(doc, panel(doc, 0), None)
    assert drawn(doc, 0)[0]["mode"] == "height"


def test_a_new_layer_takes_the_height_of_panels_that_have_one():
    doc = small()
    de.set_height(doc, panel(doc, 0), 6.0)
    lid = de.add_shared(doc, "plan", dict(type="fill", on=True, field="w", z=1.0))
    assert drawn(doc, 0)[-1]["z"] == 6.0 and drawn(doc, 1)[-1]["z"] == 1.0
    assert doc["layers"][lid]["z"] == 1.0


def test_own_height_ticked_on_the_shared_layer_shows_the_shared_height():
    doc = small()
    de.set_height(doc, panel(doc, 0), 6.0)
    de.write_shared(doc, "l0", dict(z_fixed=True))
    assert drawn(doc, 0)[0]["z"] == 1.0


def test_own_height_ticked_in_the_panel_keeps_its_z():
    doc = small()
    de.set_height(doc, panel(doc, 0), 6.0)
    de.write_panel(doc, panel(doc, 0), 0, dict(z_fixed=True, z=2.5))
    assert drawn(doc, 0)[0]["z"] == 2.5


# ------------------------------------------------------------------ time zero
def two_runs():
    doc = small()
    panel(doc, 1)["run"] = "r1"
    panel(doc, 2)["run"] = "r1"
    return doc


def test_time_zero_of_a_run_moves_its_panels_to_stay_lined_up():
    doc = two_runs()
    de.set_t0(doc, "r1", 5.0)
    assert doc["runs"][1]["t0_min"] == 5.0
    assert [panel(doc, i)["time_s"] for i in (0, 1, 2)] == [600.0, 1500.0, 2100.0]


def test_time_zero_of_the_reference_run_moves_the_others():
    doc = two_runs()
    de.set_t0(doc, "r0", 5.0)
    assert [panel(doc, i)["time_s"] for i in (0, 1, 2)] == [600.0, 900.0, 1500.0]


def test_time_zero_of_a_figure_of_one_run_only_relabels():
    doc = small()
    de.set_t0(doc, "r0", 5.0)
    assert [panel(doc, i)["time_s"] for i in (0, 1, 2)] == [600.0, 1200.0, 1800.0]


def test_time_zero_keeps_times_when_runs_pair_by_output_number():
    doc = two_runs()
    doc["runs"][1]["outputs_s"] = [0.0, 1200.0]
    de.set_t0(doc, "r1", 5.0)
    assert panel(doc, 1)["time_s"] == 1200.0


# ------------------------------------------------------------------ fill panels
def test_fill_by_time_writes_ordinary_panels_and_layers_stay():
    doc = small()
    made, gone = filling.fill_panels(doc, 2, 2, "none", "times",
                                dict(times=[0.0, 300.0, 600.0, 900.0]), run="r0")
    assert (made, gone) == (4, 0) and doc["grid"]["rows"] == 2
    cells = {tuple(p["cell"][:2]): p for p in doc["panels"]}
    assert sorted(p["time_s"] for p in doc["panels"]) == [0.0, 300.0, 600.0, 900.0]
    assert cells[(1, 1)]["time_s"] == 900.0 and cells[(0, 1)]["time_s"] == 300.0
    assert "steps" not in doc and "rule" not in doc["grid"]
    assert panel(doc, 1)["layers"][0]["over"] == dict(vmax=40.0)  # (layers stay)
    assert panel(doc, 3)["layers"] == [dict(ref="l0", over={}), dict(ref="l1", over={})]


def test_fill_a_panel_already_at_a_step_goes_there_keeping_what_was_set_on_it():
    doc = small()
    panel(doc, 1)["title"] = "kept"
    filling.fill_panels(doc, 1, 3, "none", "times", dict(times=[1200.0, 1800.0, 2400.0]), run="r0")
    assert panel(doc, 1)["cell"][:2] == [0, 0] and panel(doc, 1)["title"] == "kept"
    assert panel(doc, 2)["cell"][:2] == [0, 1]
    assert panel(doc, 0)["time_s"] == 2400.0  # (the one left takes what is left)


def test_fill_fewer_cells_says_how_many_went_and_the_rest_is_gone():
    doc = small()
    made, gone = filling.fill_panels(doc, 1, 2, "none", "times", dict(times=[600.0, 1200.0]), run="r0")
    assert (made, gone) == (2, 1) and {p["id"] for p in doc["panels"]} == {0, 1}


def test_fill_an_empty_step_is_an_empty_cell():
    doc = small()
    filling.fill_panels(doc, 1, 3, "none", "times", dict(times=[600.0, None, 1800.0]), run="r0")
    assert [tuple(p["cell"][:2]) for p in doc["panels"]] == [(0, 0), (0, 2)]


def test_fill_runs_by_times_moves_times_with_time_zero():
    doc = small()
    doc["runs"][1]["t0_min"] = 5.0
    filling.fill_panels(doc, 2, 2, "runs", "times", dict(runs=["r0", "r1"], times=[600.0, 1200.0]))
    cells = {tuple(p["cell"][:2]): p for p in doc["panels"]}
    assert (cells[(0, 0)]["run"], cells[(0, 0)]["time_s"]) == ("r0", 600.0)
    assert (cells[(1, 1)]["run"], cells[(1, 1)]["time_s"]) == ("r1", 1500.0)


def test_fill_heights_writes_each_panels_height_and_leaving_them_clears_it():
    doc = small()
    filling.fill_panels(doc, 1, 3, "none", "heights", dict(heights=[1.0, 3.0, 6.0]), run="r0",
                   time_s=600.0)
    assert [p["z"] for p in doc["panels"]] == [1.0, 3.0, 6.0]
    assert {p["time_s"] for p in doc["panels"]} == {600.0}
    assert drawn(doc, doc["panels"][2]["id"])[0]["z"] == 6.0
    filling.fill_panels(doc, 1, 3, "none", "times", dict(times=[0.0, 60.0, 120.0]), run="r0")
    assert all("z" not in p for p in doc["panels"])
    assert drawn(doc, doc["panels"][2]["id"])[0]["z"] == 1.0


def test_fill_fields_change_each_panels_first_fill():
    doc = small()
    d = dict(field="w", vmin=-10.0, vmax=10.0, z=9.0, type="fill", on=True, mode="height")
    e = dict(d, field="dbz", vmin=0.0, vmax=60.0)
    filling.fill_panels(doc, 1, 2, "none", "fields", dict(fields=[d, e]), run="r0", time_s=600.0)
    first = doc["panels"][0]
    assert drawn(doc, first["id"])[0]["field"] == "w"
    assert drawn(doc, first["id"])[0]["z"] == 1.0  # (the height isn't a field's)
    assert drawn(doc, doc["panels"][1]["id"])[0]["field"] == "dbz"
    assert doc["layers"]["l0"]["field"] == "dbz"


def test_fill_another_grid_shape_forgets_the_old_ratios():
    doc = small()
    doc["grid"].update(widths=[1, 2, 3])
    filling.fill_panels(doc, 1, 3, "none", "times", dict(times=[0.0, 1.0, 2.0]), run="r0")
    assert doc["grid"]["widths"] == [1, 2, 3]
    filling.fill_panels(doc, 1, 2, "none", "times", dict(times=[0.0, 1.0]), run="r0")
    assert "widths" not in doc["grid"]


def test_fill_keeps_off_cells_other_kinds_hold():
    doc = small()
    doc["panels"].append(dict(id=7, kind="sounding", cell=[1, 0, 1, 1], layers=[]))
    filling.fill_panels(doc, 2, 1, "none", "times", dict(times=[0.0, 60.0]), run="r0")
    assert {tuple(p["cell"][:2]) for p in doc["panels"] if p["kind"] == "plan"} == {(0, 0)}
    assert panel(doc, 7)["cell"][:2] == [1, 0]


def test_fill_letters_that_follow_the_count():
    doc = small()
    doc["style"]["letters"] = dict(on=True, auto=True)
    filling.fill_panels(doc, 1, 1, "none", "none", {}, run="r0", time_s=600.0)
    assert doc["style"]["letters"]["on"] is False
    doc["style"]["letters"] = dict(on=True)  # (set by hand)
    filling.fill_panels(doc, 1, 1, "none", "none", {}, run="r0", time_s=600.0)
    assert doc["style"]["letters"]["on"] is True


def test_guess_reads_how_the_panels_are_now():
    doc = small()
    was = filling.guess_fill(doc)
    assert (was["rows"], was["cols"], was["row_dim"], was["col_dim"]) == (1, 3, "none", "times")
    assert was["times"] == [600.0, 1200.0, 1800.0] and was["runs"] == ["r0"]
    doc = two_runs()
    was = filling.guess_fill(doc)
    assert (was["row_dim"], was["col_dim"]) == ("runs", "times")


def test_titles_from_what_differs():
    doc = small()
    doc["runs"][0]["label"], doc["runs"][1]["label"] = "One", "Two"
    panel(doc, 1)["run"] = "r1"
    panel(doc, 2)["run"] = "r1"
    filling.auto_titles(doc)
    assert [p["title"] for p in doc["panels"]] == ["One", "Two", "Two"]
    assert doc["style"]["run_label"]["on"] is False


def test_titles_of_panels_in_time_name_the_field():
    doc = small()
    filling.auto_titles(doc)
    assert {p["title"] for p in doc["panels"]} == {"dbz"}


def test_titles_of_rows_and_columns_go_on_top_and_left():
    doc = small()
    doc["runs"][0]["label"], doc["runs"][1]["label"] = "One", "Two"
    doc["style"]["time_label"] = dict(fmt="{min:g} min")
    filling.fill_panels(doc, 2, 2, "runs", "times", dict(runs=["r0", "r1"], times=[600.0, 1200.0]))
    de.set_t0(doc, "r1", 5.0)
    filling.auto_titles(doc)
    cells = {tuple(p["cell"][:2]): p for p in doc["panels"]}
    assert (cells[(0, 0)]["title"], cells[(0, 1)]["title"]) == ("10 min", "20 min")
    assert (cells[(1, 0)]["title"], cells[(1, 1)]["title"]) == ("", "")
    assert (cells[(0, 0)]["rowlabel"], cells[(1, 0)]["rowlabel"]) == ("One", "Two")
    assert "rowlabel" not in cells[(0, 1)]


# ------------------------------------------------------------------ look at each level
def _look(key):
    from atmo3d.figures import schema as S
    return S.row(f"look.{key}")


def test_look_goes_to_the_style_the_kind_or_the_panel():
    from atmo3d.figures.schema import where as W
    doc = small()
    doc["style"]["font"] = dict(size=10.0)
    doc["kinds"]["plan"] = dict(axes=dict(xlabel="x"))
    figure, kind, one = Where("figure"), Where("kind", "plan"), Where("panel", "plan", 1)
    W.write(doc, _look("font.size"), figure, 12.0)
    assert doc["style"]["font"]["size"] == 12.0
    W.write(doc, _look("axes.xlabel"), kind, "km")
    assert doc["kinds"]["plan"]["axes"]["xlabel"] == "km"
    W.write(doc, _look("axes.xlabel"), one, "own")
    assert panel(doc, 1)["opts"]["axes"]["xlabel"] == "own"
    assert W.value(doc, _look("axes.xlabel"), one) == "own"
    assert W.value(doc, _look("axes.xlabel"), kind) == "km"
    assert W.value(doc, _look("axes.xlabel"), Where("panel", "plan", 0)) == "km"
    assert W.value(doc, _look("font.size"), one) == 12.0


def test_look_of_a_kinds_block_from_the_figure_reaches_every_kind():
    from atmo3d.figures.schema import where as W
    doc = small()
    doc["kinds"] = dict(plan=dict(axes={}), sounding=dict(axes={}))
    W.write(doc, _look("axes.title_bold"), Where("figure"), False)
    assert doc["kinds"]["sounding"]["axes"]["title_bold"] is False
    assert doc["kinds"]["plan"]["axes"]["title_bold"] is False


def test_look_a_panels_own_goes_back():
    from atmo3d.figures.schema import where as W
    doc = small()
    one = Where("panel", "plan", 1)
    W.write(doc, _look("axes.xlabel"), one, "own")
    assert W.own(doc, _look("axes.xlabel"), one) and not W.own(doc, _look("axes.ylabel"), one)
    assert not W.own(doc, _look("axes.xlabel"), Where("panel", "plan", 0))
    W.take_back(doc, _look("axes.xlabel"), one)
    assert "opts" not in panel(doc, 1)


def test_letters_set_by_hand_stop_following_the_panel_count():
    from atmo3d.figures.schema import where as W
    doc = small()
    doc["style"]["letters"] = dict(on=True, auto=True)
    W.write(doc, _look("letters.on"), Where("figure"), False)
    assert doc["style"]["letters"] == dict(on=False, auto=False)


def test_every_section_of_a_plan_view_has_rows():
    from atmo3d.figures import schema as S
    for level in ("figure", "kind", "panel", "inset"):
        for sec in S.sections(["plan"], level=level):
            assert S.rows_of(sec, ["plan"], level=level), (level, sec)
