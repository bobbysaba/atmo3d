"""The nodes of a figure document (figures/edit/nodes.py): its places, their names and what each
speaks for."""
import pytest


from atmo3d.figures.edit import nodes


def small_doc():
    fill = dict(type="fill", field="dbz", run=None)
    return dict(
        version=3, size=[8.0, 6.0], grid=dict(rows=1, cols=3), style={}, kinds={}, sections={},
        runs=[dict(id="r0", path="/x/one"), dict(id="r1", path="/x/two", label="Two"),
              dict(id="r2", path="/x/three")],
        layers={"l0": fill},
        panels=[
            dict(id=7, kind="sounding", cell=[0, 2, 1, 1], run=None, time_s=None, title="",
                 layers=[dict(type="sounding", label="Inflow", run="r0")]),
            dict(id=0, kind="plan", cell=[0, 0, 1, 1], run="r0", time_s=600.0, title="Early",
                 layers=[dict(ref="l0", over=dict(field="w"))]),
            dict(id=1, kind="plan", cell=[0, 1, 1, 1], run="r1", time_s=1200.0, title="",
                 layers=[dict(ref="l0", over={})], letter=25)])


def every_node(doc):
    """Every place of figure document doc an edit can be made at, in reading order: the figure,
    the runs, then each kind, its panels, their layers and insets."""
    from atmo3d.figures import draw as figdraw
    from atmo3d.figures.edit import nodes
    panels = nodes.in_order(doc)
    out = [nodes.FIGURE, nodes.RUNS]
    for kind in dict.fromkeys(p["kind"] for p in panels):
        out.append(nodes.KIND_PREFIX + kind)
        for p in (p for p in panels if p["kind"] == kind):
            out.append(f"panel:{p['id']}")
            out += [f"layer:{p['id']}:{j}" for j in range(len(figdraw.panel_layers(doc, p)))]
            out += [f"inset:{p['id']}:{ins['id']}" for ins in p.get("insets") or []]
    return out


def test_the_places_of_a_figure_in_words():
    from atmo3d.figures import draw as figdraw
    doc = small_doc()
    assert every_node(doc) == ["figure", "runs", "kind:plan", "panel:0", "layer:0:0", "panel:1",
                               "layer:1:0", "kind:sounding", "panel:7", "layer:7:0"]
    assert nodes.kind_name("plan", 2) == "plan views (2)"
    lays = {p["id"]: figdraw.panel_layers(doc, p)[0][1] for p in doc["panels"]}
    assert nodes.layer_name(lays[0]) == "Fill · w"  # (what differs in this panel)
    assert nodes.layer_name(lays[7]) == "Sounding · Inflow"


def test_letters_follow_the_reading_order_not_the_list():
    assert nodes.letters(small_doc()) == {0: "a", 1: "z", 7: "c"}


def test_what_a_node_speaks_for():
    doc = small_doc()
    assert nodes.outlined(doc, "figure") == nodes.outlined(doc, "runs") == []
    assert sorted(nodes.outlined(doc, "kind:plan")) == [0, 1]
    assert nodes.outlined(doc, "panel:7") == nodes.outlined(doc, "layer:7:0") == [7]
    assert nodes.scope(doc, "kind:plan") == "Applies to all plan views (2)"
    assert nodes.scope(doc, "panel:0") == "Applies to panel a only"
    assert nodes.scope(doc, "layer:1:0") == "Applies to panel z only"
    assert nodes.scope(doc, "figure") == "Applies to the whole figure"


@pytest.mark.parametrize("node, there", [
    ("figure", True), ("runs", True), ("kind:plan", True), ("kind:th", False), ("panel:7", True),
    ("panel:8", False), ("layer:0:0", True), ("layer:0:1", False), ("layer:8:0", False)])
def test_still_there(node, there):
    assert nodes.still_there(small_doc(), node) is there
