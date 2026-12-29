"""The ends of axes and colorbars typed over in the Figures Studio's picture (atmo3d.api.limits)."""
import pytest

pytest.importorskip("fastapi")

from atmo3d.api.limits import _place
from atmo3d.figures.schema import BY_KEY, where as W
from atmo3d.figures.schema.where import Where

from test_api_studio import app, edit, file, new, preview, studio  # noqa: F401


def ends(client, panel, axis):
    return {e["end"]: e for e in preview(client)["limits"] if (e["panel"], e["axis"]) == (panel, axis)}


def type_(client, panel, axis, end, value, status=200):
    return edit(client, "limit", status, panel=panel, axis=axis, end=end, value=value, frame=None)


def test_every_row_is_a_setting():
    from atmo3d.api.limits import BOX, HALF, MODE, ROWS
    for row in [MODE, HALF, BOX, *(r for rows in ROWS.values() for r in rows if r),
                "look.dist.xmin", "look.dist.ymin", "look.dist.ymin~ecdf", "look.dist.ymax~ecdf"]:
        assert row in BY_KEY


def test_a_map_and_its_colorbar(studio):  # noqa: F811
    new(studio, ("plan", [0, 0, 1, 1]), ("plan", [0, 1, 1, 1]))
    a, b = (p["id"] for p in studio.figure["panels"])
    edit(studio, "set", at=dict(level="kind", kind="plan"), row="look.axes.ticklabels", value="all")
    type_(studio, a, "x", 1, 10.0, 409)  # (no picture of it yet)
    x = ends(studio, a, "x")
    assert x[0]["drawn"] is False  # (no number at the end itself: the page writes it)
    lo, hi = x[0]["values"]
    type_(studio, a, "x", 1, lo - 1, 422)
    type_(studio, a, "x", 1, hi - 5)
    assert ends(studio, a, "x")[1]["values"] == pytest.approx([lo, hi - 5])
    other = [e for e in preview(studio)["limits"] if e["panel"] == b and e["axis"] == "x"]
    assert all(e["values"] == pytest.approx([lo, hi]) for e in other)
    assert W.value(file(studio), BY_KEY["look.domain.mode"], Where("panel", "plan", a)) == "box"

    bar = next(e for e in preview(studio)["limits"] if e["axis"] == "bar" and e["end"] == 1)
    type_(studio, bar["panel"], "bar", 1, 45.0)
    assert ends(studio, bar["panel"], "bar")[1]["values"] == pytest.approx([bar["values"][0], 45.0])


def test_a_map_that_follows_the_storm_still_does(studio):  # noqa: F811
    pid = studio.figure["panels"][0]["id"]
    doc = file(studio)
    doc["kinds"]["plan"]["domain"] = dict(doc["kinds"]["plan"].get("domain") or {}, mode="storm", half=12.5)
    where = Where("panel", "plan", pid)

    class Studio:
        shown, origins = {}, {}
    from atmo3d.api.limits import HALF, Limit
    limit = Limit(action="limit", panel=pid, axis="x", end=0, value=-20.0)
    assert limit._area(doc, Studio, where, (-12.5, 12.5)) == {HALF: 20.0}
    with pytest.raises(ValueError, match="centred"):
        Limit(action="limit", panel=pid, axis="x", end=1, value=-1.0)._area(doc, Studio, where, (-12.5, 12.5))


def test_outer_numbers_speak_for_every_map(studio):  # noqa: F811
    (a, *_, last) = (p["id"] for p in studio.figure["panels"])  # (six maps, numbers on the outer ones)
    lo, hi = ends(studio, a, "y")[0]["values"]
    assert not ends(studio, studio.figure["panels"][1]["id"], "y")
    type_(studio, a, "y", 0, lo + 5)
    shown = [e["values"] for e in preview(studio)["limits"] if e["axis"] == "y"]
    assert len(shown) == 4 and all(v == pytest.approx([lo + 5, hi]) for v in shown)
    edit(studio, "limit", 409, panel=last, axis="x", end=0, value=0.0, frame=1)  # (not the time shown)


def test_shared_limits_are_set_in_every_panel(studio):  # noqa: F811
    new(studio, ("plan", [0, 0, 1, 1]), ("plan", [0, 1, 1, 1]))
    a, b = (p["id"] for p in studio.figure["panels"])
    edit(studio, "set", at=dict(level="kind", kind="plan"), row="look.axes.ticklabels", value="all")
    lo, hi = ends(studio, a, "y")[0]["values"]
    type_(studio, a, "y", 0, lo + 4)  # (a's alone, until they share)
    edit(studio, "set", at=dict(level="kind", kind="plan"), row="look.axes.share", value="both")
    assert _place(file(studio), a, "y")[2]
    assert ends(studio, a, "y")[0]["values"] == pytest.approx([lo, hi])
    assert ends(studio, a, "y")[0]["note"]
    type_(studio, a, "y", 0, lo + 8)
    assert ends(studio, a, "y")[0]["values"] == pytest.approx([lo + 8, hi])


@pytest.mark.parametrize("kind", ["th", "line", "sounding", "xsec", "dist", "profile", "joint", "azim"])
def test_plots(studio, kind):  # noqa: F811
    new(studio, (kind, [0, 0, 1, 1]))
    pid = studio.figure["panels"][0]["id"]
    if kind not in ("sounding", "xsec"):
        edit(studio, "layers", at=dict(level="panel", kind=kind, pid=pid), how="add", type=kind)
    y = ends(studio, pid, "y")
    assert set(y) == ({1} if kind == "xsec" else {0, 1})
    lo, hi = y[1]["values"]
    type_(studio, pid, "y", 1, lo + 0.75 * (hi - lo))
    # (an end left automatic may move with it: a histogram's bins; and so only this one is checked)
    assert ends(studio, pid, "y")[1]["values"][1] == pytest.approx(lo + 0.75 * (hi - lo), rel=1e-3)
    x = ends(studio, pid, "x")
    if kind == "xsec":
        assert not x
        return
    lo, hi = x[0]["values"]
    type_(studio, pid, "x", 0, lo + 0.25 * (hi - lo))
    assert ends(studio, pid, "x")[0]["values"][0] == pytest.approx(lo + 0.25 * (hi - lo), rel=1e-3)
