"""Canvas gestures use the same document operations and undo as Layout."""

import pytest

from conftest import new_spec
from atmo3d.figures import spec as fg

from atmo3d.figures.click import Part
from atmo3d.figures.shell import docedit as de
from atmo3d.figures.shell.canvas import guides


@pytest.fixture
def pair(two_plans):
    two_plans.auto.value = False
    two_plans.open_doc(fg.to_doc(new_spec(two_plans.ed, "plan", 1, 2)))
    return two_plans


def preview(sh):
    step = 1 / len(sh.doc["panels"])
    boxes = {p["id"]: [0.05 + i * step, (i + 1) * step - .05, .1, .9]
             for i, p in enumerate(sh.doc["panels"])}
    sh._boxes = boxes
    sh.placing.took(sh.doc, {}, boxes, {})
    return sh.placing


def test_swap_and_undo(pair):
    sh = pair
    a, b = sh.doc["panels"]
    a.setdefault("opts", {})["axes"] = dict(title_loc="left")
    sh.doc["annotations"].append(de.new_annotation("text", a["id"]))
    before = de.plain(sh.doc)
    pl = preview(sh)
    pl.mode.value = "arrange"
    assert len(sh.image.guides) == 2
    pl.drag((.25, .3), (.75, .4))
    assert a["cell"] == [0, 1, 1, 1] and b["cell"] == [0, 0, 1, 1]
    assert a["opts"]["axes"]["title_loc"] == "left"
    assert sh.doc["annotations"] == before["annotations"]
    assert not sh.image.guides
    pl.drag((.25, .3), (.75, .4))  # stale preview
    sh.undo()
    assert sh.doc == before
    pl.mode.value = ""
    assert not sh.image.guides


def test_resize_and_collision(pair):
    sh = pair
    de.set_grid(sh.doc, 2, 2)
    pl = preview(sh)
    pl.mode.value = "resize"
    n = len(sh._hist)
    pl.drag((.25, .3), (.75, .4))
    assert len(sh._hist) == n and "there" in sh.status.object
    pl.drag((.25, .3), (.25, .96))
    assert sh.doc["panels"][0]["cell"] == [0, 0, 2, 1]
    pl.took(sh.doc, {}, sh._boxes, {})
    pl.mode.value = "arrange"
    pl.drag((.25, .3), (.75, .4))
    assert len(sh._hist) == n + 1
    pl.mode.value = "resize"
    pl.drag((.25, .8), (.25, .3))
    assert sh.doc["panels"][0]["cell"] == [0, 0, 1, 1]


def test_copy_setting(pair):
    sh = pair
    de.set_grid(sh.doc, 1, 3)
    a, b = sh.doc["panels"]
    de.copy_panel(sh.doc, b["id"], (0, 2))
    a.setdefault("opts", {})["axes"] = dict(title_loc="left", title_bold=False)
    before = de.plain(sh.doc)
    pl = preview(sh)
    pl.mode.value = "copy_setting"
    c = pl.canvas
    c.source.value = a["id"]
    pl.click(.5, .4)
    assert c.targets.value == [b["id"]]
    c.targets.value = [p["id"] for p in sh.doc["panels"][1:]]
    c.copy()
    for p in sh.doc["panels"][1:]:
        assert p["opts"]["axes"]["title_loc"] == "left"
        assert "title_bold" not in p["opts"]["axes"]
    c.copy()  # no-op
    sh.undo()
    assert sh.doc == before


@pytest.mark.parametrize("part,block,key,expected", [
    ("legend", "legend", "loc", "lower left"),
    ("figure legend", "legend", "loc", "lower left"),
    ("colorbar", "colorbar", "location", "left")])
def test_position(pair, part, block, key, expected):
    sh = pair
    pl = preview(sh)
    pl.mode.value = "keys"
    pid = sh.doc["panels"][0]["id"]
    sh._parts = [Part((.2, .3, .1, .2), None if part == "figure legend" else pid, part, (pid,))]
    before = de.plain(sh.doc)
    pl.drag((.25, .15), (.05, .7))
    assert sh.doc["style"][block][key] == expected
    if part == "colorbar":
        assert sh.doc["style"][block]["orientation"] == "vertical"
    sh.undo()
    assert sh.doc == before


def test_weighted_span_and_empty_cells():
    doc = dict(grid=dict(rows=1, cols=4, widths=[1, 3, 2, 1]),
               panels=[dict(id=8, cell=[0, 0, 1, 2])])
    boxes = {8: [0, .4, .1, .9]}
    cells = guides(doc, boxes, resize=True)
    assert cells[0, 1] == pytest.approx([.1, .4, .1, .9])
    assert cells[0, 2][:2] == pytest.approx([.4, .8])
    assert guides(doc, boxes)[0, 0] == boxes[8]


def test_own_legend_stays_local():
    doc = dict(panels=[dict(id=4, kind="line"), dict(id=5, kind="line")])
    de.position_key(doc, Part((0, 1, 0, 1), 4, "own legend"), "lower right")
    assert doc["panels"][0]["opts"]["ts"]["legend_loc"] == "lower right"
    assert "opts" not in doc["panels"][1]


def test_copy_rejects_incompatible_group_before_writing():
    doc = dict(panels=[dict(id=1, kind="plan", opts=dict(time_label=dict(on=False))),
                       dict(id=2, kind="plan"), dict(id=3, kind="line")])
    with pytest.raises(ValueError):
        de.copy_property(doc, 1, [2, 3], "look.time_label.on")
    assert "opts" not in doc["panels"][1]


def test_comparison_swap_preserves_arrays_and_overrides(pair, demo_root):
    import os
    import numpy as np
    from atmo3d.figures import starters

    sh, ed = pair, pair.ed
    other = ed.open_run(os.path.join(demo_root, "demo", "supercell_weak"))
    fields = [ed.F.role("refl"), ed.F.role("w")]
    sh.open_doc(starters.make(ed, "compare", fields, 1, [3600, 3600], other))
    p = sh.doc["panels"][0]
    p["layers"][0]["over"]["vmax"] = 42
    before = de.plain(sh.doc)
    data = ed.panel_data(sh.doc)
    boxes = {}
    for panel in sh.doc["panels"]:
        i, j, _, _ = panel["cell"]
        boxes[panel["id"]] = [j / 2, (j + 1) / 2, i / 3, (i + 1) / 3]
    sh.placing.took(sh.doc, {}, boxes, data)
    sh.placing.mode.value = "arrange"
    sh.placing.drag((.2, .2), (.7, .8))
    assert p["cell"] == [2, 1, 1, 1]
    assert p["layers"][0]["over"]["vmax"] == 42
    after = ed.panel_data(sh.doc)
    for pid in data:
        np.testing.assert_equal(after[pid]["L0"], data[pid]["L0"])
    sh.undo()
    assert sh.doc == before
