"""New figure presets, editable shared scales and safe comparisons."""
import json
import os
from copy import copy
from types import SimpleNamespace

import numpy as np
import pytest

from atmo3d.figures import starters, spec as fg
from conftest import render


@pytest.fixture
def other(ed, demo_root):
    return ed.open_run(os.path.join(demo_root, "demo", "supercell_weak"))


@pytest.mark.parametrize("layout", ["evolution", "section", "compare"])
def test_starter_document(ed, other, layout):
    times = starters.evolution_times(ed.run, 1)
    fields = [ed.F.role("refl")]
    if layout == "compare":
        fields.append(ed.F.role("w"))
        times = [times[0]] * 2
    doc = starters.make(ed, layout, fields, 1, times, other)
    doc["panels"][0]["title"] = "Edited"
    assert len(doc["panels"]) == (2 if layout == "section" else 6)
    reopened = fg.doc_defaults(json.loads(json.dumps(doc)), ed.run, ed.F, ed.v.t, "")
    assert reopened["panels"][0]["title"] == "Edited"
    _, data, fig = render(ed, reopened)
    assert len(data) == len(doc["panels"])
    assert all("L0" in d for d in data.values()), [d.get("missing") for d in data.values()]
    if layout == "section":
        assert "lines" in data[0] and doc["panels"][1]["kind"] == "xsec"
        xa, _, xb, *_ = data[0]["lines"][0]
        assert data[0]["xlim"][0] < xa < xb < data[0]["xlim"][1]
        np.testing.assert_allclose(data[1]["x"][[0, -1]], [xa, xb])
    elif layout == "compare":
        for col in range(2):
            a, b, d = [data[p["id"]]["L0"] for p in reopened["panels"][col::2]]
            np.testing.assert_allclose(d, b - a)


def test_gallery(shell_viewer, demo_root):
    from conftest import fresh_shell
    sh = fresh_shell(shell_viewer, 1)
    ed = sh.ed
    ed.open_quick()
    g = ed.layouts
    for key in ("evolution", "section", "compare"):
        g.cards[key].clicks += 1
        if key == "compare":
            assert ed.qs_go.disabled
            path = os.path.join(demo_root, "demo", "supercell_weak")
            assert path in g.run.options.values()
            g.run.value = path
        assert not ed.qs_go.disabled, g.note.object
        ed.qs_size.value = "6.5"
        ed.qs_style.value = "ams"
        ed.qs_go.clicks += 1
        assert sh.doc["size"][0] == 6.5 and sh.doc["export"]["format"] == "pdf"
        assert len(sh.doc["panels"]) == (2 if key == "section" else 6)
        if key == "compare":
            from atmo3d.figures.checks import linked_scales
            import panel as pn
            p = sh.doc["panels"][2]
            p["layers"][0]["over"]["vmax"] = 42
            sh.export.open()
            view = sh.export.checks
            view.show(sh.doc, list(linked_scales(sh.doc)))
            view.results.select(pn.widgets.Button)[0].clicks += 1
            assert sh.node == f"layer:{p['id']}:0"
        ed.open_quick()
        assert g.custom.visible and not g.inputs.visible


def test_time_zero_and_reversal(ed, other):
    field = ed.F.role("w")
    t, u = [float(x) for x in ed.run.times[1:3]]
    for reverse in (False, True):
        doc = starters.make(ed, "compare", [field], 2, [t, u], other,
                            zeros=(t / 60, u / 60), reverse=reverse)
        data = ed.panel_data(doc)
        a, b, delta = [data[p["id"]] for p in doc["panels"]]
        assert [a["time_s"], b["time_s"]] == ([u, t] if reverse else [t, u])
        np.testing.assert_allclose(delta["L0"], b["L0"] - a["L0"])
        assert np.nanmax(abs(delta["L0"])) > 0
        if reverse:
            np.testing.assert_allclose(delta["L0"], -forward)
        else:
            forward = delta["L0"]
        x, y, d = [p["layers"][0]["ref"] for p in doc["panels"]]
        assert x == y != d
        diff = doc["layers"][d]
        assert diff["vmin"] == -diff["vmax"] < 0 and diff["mask_below"] is None
        assert diff["minus"]["grid"] == "refuse"


def test_linked_override_after_reopening(ed, other):
    from atmo3d.figures.checks import linked_scales
    from atmo3d.figures.shell import docedit as de
    doc = starters.make(ed, "compare", [ed.F.role("w")], 2, [3600, 3600], other)
    a, b, delta = doc["panels"]
    lid = a["layers"][0]["ref"]
    de.write_shared(doc, lid, {"vmax": 88})
    assert not list(linked_scales(doc))
    b["layers"][0]["over"]["vmax"] = 65
    de.write_shared(doc, lid, {"vmax": 77})
    reopened = fg.doc_defaults(json.loads(json.dumps(doc)), ed.run, ed.F)
    assert reopened["panels"][1]["layers"][0]["over"]["vmax"] == 65
    issue, = linked_scales(reopened)
    assert issue.panel == b["id"] and issue.other == a["id"] and "vmax" in issue.message
    assert issue.other != delta["id"]


def test_compatibility(ed, other):
    F, G = ed.F, other[1]
    field = F.role("w")
    with pytest.raises(ValueError, match="two outputs"):
        starters.evolution_times(SimpleNamespace(times=[1]), 0)
    assert starters.evolution_times(SimpleNamespace(times=[1, 2]), 1) == [1, 2]
    with pytest.raises(ValueError, match="unavailable"):
        starters.make(ed, "section", ["unknown_field"], 1, [3600])
    with pytest.raises(ValueError, match="missing"):
        starters.make(ed, "compare", [field], 1, [3600, 3620], other)
    with pytest.raises(ValueError, match="do not match"):
        starters.make(ed, "compare", [field], 1, [3600, 3900], other)
    mismatch = copy(other[0])
    mismatch.xh = ed.run.xh + 0.2
    with pytest.raises(ValueError, match="Choose a height"):
        starters.make(ed, "compare", [field], 1000, [3600, 3600], other)
    with pytest.raises(ValueError, match="coordinates"):
        starters.make(ed, "compare", [field], 1, [3600, 3600], (mismatch, G))
    different = {field: SimpleNamespace(units="knots", ndim=3)}
    assert "units" in fg.comparison_issue((ed.run, F), (other[0], different), [field])
    doc = starters.make(ed, "compare", [field], 1, [3600, 3900], other, differences=False)
    assert len(doc["panels"]) == 2 and all("minus" not in l for l in doc["layers"].values())


def test_incompatible_outputs_and_stale_selection(shell_viewer, demo_root, monkeypatch):
    from conftest import fresh_shell
    sh = fresh_shell(shell_viewer, 1)
    ed = sh.ed
    ed.open_quick()
    g = ed.layouts
    g.choose("compare")
    path = os.path.join(demo_root, "demo", "supercell_weak")
    pending = []
    with monkeypatch.context() as m:
        m.setattr(ed.v.pools["fig"], "submit", pending.append)
        g.run.value = path
        g.choose("section")
        pending.pop()()
        assert g.other is None and not ed.qs_go.disabled
    g.choose("compare")
    g.run.value = path
    g.zeros[1].value = 0.5
    assert ed.qs_go.disabled and "No matching output" in g.note.object
    g.match.value = 2
    assert not ed.qs_go.disabled and "Originals only" in g.note.object
    assert not g.settings()[0]["differences"]
    g.zeros[1].value = 5
    assert g.settings()[0]["differences"]
    g.second.value = g.first.value
    assert ed.qs_go.disabled
    g.second.value = ""
    assert not ed.qs_go.disabled and len(g.settings()[0]["fields"]) == 1


def test_grid_reference_and_units(ed, other, monkeypatch):
    a, b = ed.run, other[0]
    F, G = ed.F, other[1]
    field = F.role("w")
    fake = SimpleNamespace(grid=True, xh=b.xh, yh=b.yh, geo=object(), height_units=b.height_units)
    assert "projections" in fg.grid_issue(a, fake)
    fake.height_units = "km above the radar"
    assert "Height references" in fg.comparison_issue((a, F), (fake, G), [field])
    doc = starters.make(ed, "compare", [field], 1, [3600, 3600], other)
    monkeypatch.setattr(b, "height_units", "km above the radar")
    data = ed.panel_data(doc)
    assert "L0" in data[0] and "L0" in data[1]
    assert "Height references" in data[2]["missing"]
