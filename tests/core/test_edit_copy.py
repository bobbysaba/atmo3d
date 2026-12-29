"""The figure legend placed for one panel (figures/edit/filling.position_key)."""

from atmo3d.figures.click import Part
from atmo3d.figures.edit import filling


def test_own_legend_stays_local():
    doc = dict(panels=[dict(id=4, kind="line"), dict(id=5, kind="line")])
    filling.position_key(doc, Part((0, 1, 0, 1), 4, "own legend"), "lower right")
    assert doc["panels"][0]["opts"]["ts"]["legend_loc"] == "lower right"
    assert "opts" not in doc["panels"][1]
