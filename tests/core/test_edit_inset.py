"""Zoom insets, in the document and in the drawing."""
import numpy as np
import pytest

from matplotlib.backends.backend_agg import FigureCanvasAgg

from atmo3d.figures import draw as figdraw, spec as fg

from atmo3d.figures import schema as S
from atmo3d.figures.schema.where import Where
from atmo3d.figures.edit import docedit as de, nodes


def doc_of(*panels):
    return dict(version=3, size=[6.0, 3.0], grid=dict(rows=1, cols=max(len(panels), 1)), style={},
                kinds=dict(plan=dict(domain=dict(mode="full", half=12.5, box=None), coords="grid")),
                runs=[dict(id="r0", path="/x/one", t0_min=0.0, label="a")], sections={},
                layers=dict(l0=dict(type="fill", field="dbz", z=1.0, on=True)),
                panels=list(panels), annotations=[])


def panel(pid, c=0, kind="plan", **more):
    return dict(id=pid, kind=kind, cell=[0, c, 1, 1], run="r0", time_s=600.0, title="",
                layers=[dict(ref="l0", over={})], **more)


BOX = dict(domain=dict(mode="box", box=[0.0, 4.0, 0.0, 2.0]))


def test_a_figure_without_insets_resolves_as_it_did():
    res = figdraw.resolve(doc_of(panel(0, insets=[])))
    assert "insets" not in res["panels"][0]


def test_an_inset_shows_the_panels_layers_until_it_has_its_own():
    doc = doc_of(panel(0, insets=[dict(id=3, opts=BOX)]))
    res = figdraw.resolve(doc)
    q = figdraw.panel_or_inset(res, -3)
    assert q["id"] == -3 and q["layers"] == res["panels"][0]["layers"]
    doc["layers"]["l0"]["z"] = 2.0
    assert figdraw.panel_or_inset(figdraw.resolve(doc), -3)["layers"][0]["z"] == 2.0
    de.own_inset_layers(doc, 0, 3, True)
    de.write_panel(doc, de.inset_by_id(doc["panels"][0], 3), 0, dict(z=5.0))
    assert doc["panels"][0]["layers"] == [dict(ref="l0", over={})]
    res = figdraw.resolve(doc)
    assert figdraw.panel_or_inset(res, -3)["layers"][0]["z"] == 5.0
    assert res["panels"][0]["layers"][0]["z"] == 2.0
    de.own_inset_layers(doc, 0, 3, False)
    assert figdraw.panel_or_inset(figdraw.resolve(doc), -3)["layers"][0]["z"] == 2.0


def test_an_insets_area_is_its_own_and_reaches_what_it_reads():
    doc = doc_of(panel(0, insets=[dict(id=1, opts=BOX)]))
    assert fg.one_panel(doc, -1)["domain"]["box"] == [0.0, 4.0, 0.0, 2.0]
    assert fg.one_panel(doc, 0)["domain"]["mode"] == "full"


def test_a_plan_window_can_follow_the_storm_from_off_centre():
    spec = dict(domain=dict(mode="storm", half=2.0, off=[1.0, -1.0]))
    assert fg.plan_window(None, spec, (10.0, 20.0)) == (9.0, 13.0, 17.0, 21.0)
    spec = dict(domain=dict(mode="storm", half=2.0))
    assert fg.plan_window(None, spec, (10.0, 20.0)) == (8.0, 12.0, 18.0, 22.0)


def test_new_insets_sit_away_from_what_they_show_with_ids_of_their_own():
    doc = doc_of(panel(0), panel(1, 1))
    lims = ((0.0, 10.0), (0.0, 10.0))
    a = de.add_inset(doc, 0, [1.0, 2.0, 1.0, 2.0], lims)
    b = de.add_inset(doc, 1, [8.0, 9.0, 8.0, 9.0], lims)
    assert a["loc"] == "upper right" and b["loc"] == "lower left"
    assert a["id"] != b["id"]
    new = de.copy_panel(doc, 0, (0, 2))
    assert new["insets"][0]["id"] not in (a["id"], b["id"])
    assert new["insets"][0]["opts"] == a["opts"]


def test_a_new_inset_of_a_panel_following_the_storm_follows_it():
    doc = doc_of(panel(0))
    ins = de.add_inset(doc, 0, [12.0, 16.0, 19.0, 21.0], center=(10.0, 20.0))
    assert ins["opts"]["domain"] == dict(mode="storm", half=2.0, off=[4.0, 0.0])


def test_a_cross_sections_inset_keeps_a_view():
    doc = doc_of(panel(0, kind="xsec"))
    ins = de.add_inset(doc, 0, [-2.0, 2.0, 0.0, 4.0], ((-10.0, 10.0), (0.0, 6.0)))
    assert ins["view"] == [-2.0, 2.0, 0.0, 4.0] and "opts" not in ins


def test_times_move_an_insets_own_layers_and_templates_keep_it():
    doc = doc_of(panel(0, insets=[dict(id=1, opts=BOX, layers=[
        dict(type="contour", field="w", z=1.0, time_s=600.0),
        dict(type="contour", field="w", z=1.0, time_s=600.0, time_lock=True)])]))
    moved = fg.shift_times(doc, 60.0)
    lays = moved["panels"][0]["insets"][0]["layers"]
    assert lays[0]["time_s"] == 660.0 and lays[1]["time_s"] == 600.0
    tpl = fg.template(doc, "t")
    assert tpl["panels"][0]["insets"][0]["opts"] == BOX


def test_a_shared_layer_goes_from_an_insets_own_list_too():
    doc = doc_of(panel(0, insets=[dict(id=1, layers=[dict(ref="l0", over={})])]))
    de.remove_shared(doc, "plan", "l0")
    assert doc["panels"][0]["insets"][0]["layers"] == [] and "l0" not in doc["layers"]


def test_a_shared_layer_an_inset_draws_alone_stays():
    doc = doc_of(panel(0, insets=[dict(id=1, layers=[dict(ref="l0", over={})])]))
    de.remove_in_panel(doc, doc["panels"][0], 0)
    assert "l0" in doc["layers"]


def test_keeping_a_layer_apart_takes_insets_along():
    doc = doc_of(panel(0, insets=[dict(id=1, layers=[dict(ref="l0", over={})])]))
    new = de.split_shared(doc, "plan", "l0")
    assert doc["panels"][0]["insets"][0]["layers"][0]["ref"] == new


def test_a_panels_height_reaches_an_insets_own_layers():
    doc = doc_of(panel(0, insets=[dict(id=1, layers=[dict(type="fill", field="dbz", z=1.0)])]))
    de.set_height(doc, doc["panels"][0], 3.0)
    assert doc["panels"][0]["insets"][0]["layers"][0]["z"] == 3.0


def test_an_inset_is_a_place_of_its_own():
    doc = doc_of(panel(0, insets=[dict(id=4)]))
    assert nodes.still_there(doc, "inset:0:4") and not nodes.still_there(doc, "inset:0:5")
    assert nodes.outlined(doc, "inset:0:4") == [-4]
    assert nodes.panel_of(doc, "inset:0:4")["id"] == 0
    assert "inset 1 of panel a" in nodes.scope(doc, "inset:0:4")


def test_an_inset_reads_through_its_panel_and_writes_its_own():
    from atmo3d.figures import schema as S
    from atmo3d.figures.schema import where as W
    doc = doc_of(panel(0, opts=dict(coords="storm"), insets=[dict(id=1)]))
    at, mode = Where("inset", "plan", 0, 1), S.row("look.domain.mode")
    assert W.value(doc, S.row("look.coords"), at) == "storm"
    W.write(doc, mode, at, "box")
    assert doc["panels"][0]["insets"][0]["opts"]["domain"]["mode"] == "box"
    assert W.own(doc, mode, at)
    W.take_back(doc, mode, at)
    assert "opts" not in doc["panels"][0]["insets"][0]
    assert doc["panels"][0]["opts"] == dict(coords="storm")


# ------------------------------------------------------------------ the drawing
def plan_data(x0=0.0, x1=10.0):
    x = np.linspace(x0, x1, 21)
    return dict(x=x, y=x, xlim=(x0, x1), ylim=(x0, x1), origin=np.zeros(2), time_s=600.0,
                L0=np.outer(x, x).astype(float))


def fill_doc(**inset):
    doc = doc_of(panel(0, insets=[dict(dict(id=1, opts=BOX), **inset)]))
    doc["layers"]["l0"].update(cmap="viridis", vmin=0.0, vmax=100.0, levels=11)
    return doc


def _drawn(doc, data):
    fig = figdraw.draw(doc, data)
    fig.canvas = FigureCanvasAgg(fig)
    fig.canvas.draw()
    return fig


def test_the_rectangle_of_an_inset():
    lims, panel_lims = ((0.0, 4.0), (0.0, 2.0)), ((0.0, 10.0), (0.0, 10.0))
    x, y, w, h = figdraw.inset_rect(dict(loc="lower left", size=0.4), lims, panel_lims, True)
    assert (x, y, w) == (figdraw.INSET_PAD, figdraw.INSET_PAD, 0.4) and h == pytest.approx(0.2)
    x, y, w, h = figdraw.inset_rect(dict(size=0.5, h=0.1), lims, panel_lims, True)
    assert x == pytest.approx(0.47) and y == pytest.approx(0.87) and h == 0.1
    assert figdraw.inset_rect(dict(loc="custom", x=0.2, y=0.3, size=0.5), lims, panel_lims, False) \
        == [0.2, 0.3, 0.5, 0.5]
    tall = figdraw.inset_rect(dict(size=0.5), ((0.0, 1.0), (0.0, 4.0)), panel_lims, True)
    assert max(tall[2:]) <= 1.0 - 2 * figdraw.INSET_PAD


def test_lines_join_sides_that_face_each_other():
    box = [0.4, 0.4, 0.2, 0.2]
    assert figdraw.inset_lines([0.7, 0.45, 0.2, 0.1], box) == [((1, 0), (0, 0)), ((1, 1), (0, 1))]
    assert figdraw.inset_lines([0.1, 0.45, 0.2, 0.1], box) == [((0, 0), (1, 0)), ((0, 1), (1, 1))]
    assert figdraw.inset_lines([0.45, 0.7, 0.1, 0.2], box) == [((0, 1), (0, 0)), ((1, 1), (1, 0))]
    assert figdraw.inset_lines([0.7, 0.7, 0.2, 0.2], box) == [((0, 1), (0, 1)), ((1, 0), (1, 0))]
    assert figdraw.inset_lines([0.1, 0.7, 0.2, 0.2], box) == [((0, 0), (0, 0)), ((1, 1), (1, 1))]


def test_an_inset_is_drawn_with_its_box_and_lines_and_leaves_the_panel_where_it_was():
    bare = _drawn(doc_of(panel(0)) | dict(layers=fill_doc()["layers"]), {0: plan_data()})
    doc = fill_doc()
    fig = _drawn(doc, {0: plan_data(), -1: plan_data(0.0, 4.0)})
    ax = fig._cv_axes[0]
    assert ax.get_position().bounds == pytest.approx(bare._cv_axes[0].get_position().bounds)
    assert list(ax._cv_insets) == [-1]
    cax = ax._cv_insets[-1]
    assert cax in ax.child_axes and cax.get_xlim() == (0.0, 4.0) and cax.get_ylim() == (0.0, 4.0)
    kinds = [type(a).__name__ for a in ax.patches]
    assert kinds.count("ConnectionPatch") == 2 and "Rectangle" in kinds


def test_an_inset_can_go_without_lines_or_box():
    fig = _drawn(fill_doc(connect=False), {0: plan_data(), -1: plan_data(0.0, 4.0)})
    assert [type(a).__name__ for a in fig._cv_axes[0].patches] == ["Rectangle"]
    fig = _drawn(fill_doc(mark=False), {0: plan_data(), -1: plan_data(0.0, 4.0)})
    assert not fig._cv_axes[0].patches


def test_an_inset_without_arrays_is_left_out():
    fig = _drawn(fill_doc(), {0: plan_data()})
    assert not getattr(fig._cv_axes[0], "_cv_insets", None)


def test_an_inset_says_it_has_no_data():
    fig = _drawn(fill_doc(), {0: plan_data(), -1: dict(time_s=600.0, missing="no box chosen")})
    cax = fig._cv_axes[0]._cv_insets[-1]
    assert "no box chosen" in [t.get_text() for t in cax.texts]


def test_arrays_of_an_inset_go_through_a_file_by_their_key(tmp_path):
    from atmo3d.figures.spec.bundle import flatten, unflatten
    keys = flatten({0: dict(a=np.arange(2)), -1: dict(a=np.arange(3))})
    np.savez(tmp_path / "d.npz", **keys)
    with np.load(tmp_path / "d.npz") as z:
        back = unflatten(z)
    assert set(back) == {0, -1} and back[-1]["a"].size == 3
