"""Advisory export checks, using the same figure and settings as a download."""

import json

import panel as pn
import pytest

from atmo3d.figures import checks, spec as fg
from conftest import new_spec


@pytest.mark.parametrize("tight,exact,clipped", [(True, False, False), (True, True, True),
                                               (False, False, True)])
def test_final_image_edges(ed, tight, exact, clipped):
    doc = fg.to_doc(new_spec(ed, "plan", 1, 1))
    doc["export"].update(tight=tight, exact_width=exact, dpi=100, pad=0.25)
    doc["panels"][0]["title"] = "Wide " * 30
    data = ed.panel_data(doc)
    found = checks.check(doc, data)
    assert any(f.setting == "size" for f in found) == clipped
    assert not any(f.other is not None for f in found)


def test_missing_and_units(ed):
    doc = fg.to_doc(new_spec(ed, "plan", 1, 2))
    fill = next(l for l in doc["layers"].values() if l["type"] == "fill")
    fill.update(units="dBZ", cbar_label="Reflectivity")
    data = ed.panel_data(doc)
    data[1] = dict(missing="no track position")
    found = checks.check(doc, data)
    assert any(f.panel == 1 and "no track position" in f.message for f in found)
    assert any(f.panel == 0 and "dBZ" in f.message for f in found)
    fill["cbar_label"] = "Reflectivity (dBZ)"
    assert not any("units" in f.message for f in checks.check(doc, data))


def test_check_and_jump(two_plans):
    sh = two_plans
    sh.open_doc(fg.to_doc(new_spec(sh.ed, "plan", 1, 1)))
    sh.edit(lambda d: d["export"].update(dpi=100, format="pdf"))
    sh._scrub_by(-1 if sh.scr_slider.value else 1)
    assert sh._dt is not None
    ex = sh.export
    ex.open()
    view = ex.checks
    view.minimum.value = 20
    state = json.dumps(sh.doc, default=float), list(sh._hist), sh._dt
    view.button.clicks += 1
    assert state == (json.dumps(sh.doc, default=float), sh._hist, sh._dt)
    note = view.results[0].object
    assert "PNG estimate for PDF" in note and "preview scrubber ignored" in note
    assert not view.button.disabled and not ex.dl.disabled
    buttons = view.results.select(pn.widgets.Button)
    assert buttons
    buttons[0].clicks += 1
    assert buttons[0].name in sh.frame.found.object and "Found" in sh.frame.found.object
    sh.edit(lambda d: d.update(suptitle="Revised"))
    assert not view.results.objects


def test_stale_results_and_errors(two_plans, monkeypatch):
    sh = two_plans
    ex = sh.export
    ex.open()
    pending = []
    monkeypatch.setattr(sh.v.pools["fig"], "submit", pending.append)
    view = ex.checks
    view.button.clicks += 1
    assert view.button.disabled
    view.minimum.value = 10
    assert not view.button.disabled
    monkeypatch.setattr(checks, "check", lambda *args: [])
    pending.pop()()
    assert not view.results.objects

    def fail(*args):
        raise ValueError("<bad input>")

    monkeypatch.setattr(checks, "check", fail)
    view.button.clicks += 1
    pending.pop()()
    assert "&lt;bad input&gt;" in view.results[0].object
    assert not view.button.disabled and not ex.dl.disabled
