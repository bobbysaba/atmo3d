"""Image tests: typical figures of the demo run against the PNGs in tests/baseline, and
save -> load -> draw of every panel kind giving the identical image.

  pytest tests/core/test_images.py               compare (a missing baseline is written)
  pytest tests/core/test_images.py --make-baselines   rewrite every baseline (then commit them)

ATMO3D_IMAGE_TOL sets the allowed RMS difference (0-255, default 3); fonts and
matplotlib versions shift pixels between machines. A failure leaves the image and a
*-failed-diff.png next to it in pytest's tmp dir."""
import os
import shutil

import numpy as np
import pytest

from atmo3d.figures import spec as fg
from conftest import difference_layer, doc_now, new_spec, swath_layer

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(TESTS, "baseline")
DPI = 72


def _png(ed, figure, path):
    """Draw a figure (every panel) at DPI into path."""
    from atmo3d.figures import draw as figdraw
    fig = figdraw.draw(figure, ed.panel_data(figure))
    fig.savefig(path, dpi=DPI)
    return figure


def _figure(ed, how):
    """The figure of each image: a document, or for "parts" the older form it was saved in."""
    new = ed.default(0)  # (from the run's first output)
    if how == "xsec":  # (the plan views' grid, as sections)
        new["kind"] = "xsec"
        fg.kind_look(new, "xsec")
        ed.open(new)
    elif how == "th":  # (max updraft near the storm)
        ed.open(ed.series_spec())
    elif how == "line":  # (the same max updraft, as a line)
        s = ed.new_form(ed.series_spec())
        s.update(kind="line", size=[7.0, 3.5], axes=dict(s["axes"], ylabel=""))
        s["series"][0]["runs"] = [0]
        ed.open(s)
    elif how == "sounding":
        ed.open(ed.sounding_spec())
    elif how == "dist":
        ed.open(ed.dist_spec())
        ed.edit(lambda d: d["kinds"]["dist"]["dist"].update(plot="violin"))
    elif how == "profile":  # (max w near the storm, at two times)
        s = new_spec(ed, "profile", 1, 1)
        s["profiles"].append(dict(s["profiles"][0], time_s=float(ed.run.times[2])))
        ed.open(s)
    elif how == "joint":  # (zvort against w at 1 km, as a 2D histogram with contours)
        s = new_spec(ed, "joint", 1, 1)
        s["joint"] = dict(s["joint"], contours=True, fit=True)
        ed.open(s)
    elif how == "azim":  # (w around the storm, with its maximum in the front-right as lines)
        s = new_spec(ed, "azim", 1, 1)
        e = s["azims"][0]
        s["azims"].append(dict(e, recipe=dict(e["recipe"], op="max", az0=0.0, az1=90.0),
                               levels="2, 6, 10"))
        ed.open(s)
    elif how == "difference":
        ed.open(difference_layer(ed, new))
    elif how == "swath":
        ed.open(swath_layer(ed, new))
    elif how == "dark":
        ed.style("dark")
    elif how == "parts":
        from combo import combine
        new.update(rows=1, cols=2, size=[8.0, 4.99], times=new["times"][:2],
                   times_s=new["times_s"][:2])
        parts = [ed.new_form(new), ed.new_form(ed.sounding_spec())]
        for p in parts:
            p["letters"] = dict(p["letters"], on=True)  # (they run on from part to part)
        return fg.plain_copy(combine(parts, like=parts[0]))
    return doc_now(ed)


@pytest.mark.parametrize("how", ["plan", "xsec", "th", "line", "sounding", "dist",
                                 "profile", "joint", "azim", "difference", "swath", "dark",
                                 "parts"])
def test_figure_matches_its_baseline(ed, tmp_path, request, how):
    from matplotlib.testing.compare import compare_images
    out = str(tmp_path / f"{how}.png")
    _png(ed, _figure(ed, how), out)
    ref = os.path.join(BASE, f"{how}.png")
    if request.config.getoption("--make-baselines", default=False) or not os.path.exists(ref):
        os.makedirs(BASE, exist_ok=True)
        shutil.copyfile(out, ref)
        pytest.skip(f"wrote {ref}: look at it, then commit it")
    tol = float(os.environ.get("ATMO3D_IMAGE_TOL", "3"))
    err = compare_images(ref, out, tol)
    assert err is None, err


@pytest.mark.parametrize("how", ["plan", "xsec", "th", "line", "sounding", "dist",
                                 "profile", "joint", "azim", "parts"])
def test_saved_figure_reopens_and_draws_the_same(ed, tmp_path, how):
    import matplotlib.image as mi
    figure = _figure(ed, how)
    if how == "parts":  # (it opens as a document)
        ed.doc = fg.older_to_doc(figure, ed.run, ed.F, ed.t, ed.track())
    before = _png(ed, doc_now(ed), str(tmp_path / "before.png"))
    out = ed.save(str(tmp_path / how), bundle=True)
    ed.open(new_spec(ed, "sounding" if how == "plan" else "plan"))  # (something else)
    ed.load(out["spec"])
    after = _png(ed, doc_now(ed), str(tmp_path / "after.png"))
    assert [p["kind"] for p in after["panels"]] == [p["kind"] for p in before["panels"]]
    a, b = mi.imread(str(tmp_path / "before.png")), mi.imread(str(tmp_path / "after.png"))
    # (2 levels: identical draws of a sounding can differ by 1 in a few pixels)
    assert a.shape == b.shape and np.abs(a - b).max() <= 2 / 255
