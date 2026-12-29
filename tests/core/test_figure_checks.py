"""Advisory export checks, using the same figure and settings as a download."""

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
