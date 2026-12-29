"""The data behind figures (figures/render.py FigureData): opening the runs itself gives the same
arrays as with runs already open, for each kind of figure."""
import os

import numpy as np
import pytest

from conftest import doc_now, new_spec


def same(a, b, where="data"):
    """Assert a == b, through dicts, lists and arrays (NaN equal to NaN)."""
    if isinstance(a, dict):
        assert isinstance(b, dict) and set(a) == set(b), f"{where}: keys differ"
        for k in a:
            same(a[k], b[k], f"{where}[{k!r}]")
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), f"{where}: lengths differ"
        for k, (x, y) in enumerate(zip(a, b)):
            same(x, y, f"{where}[{k}]")
    elif isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        a, b = np.asarray(a), np.asarray(b)
        assert a.shape == b.shape, f"{where}: shapes differ"
        if a.dtype.kind in "fc":
            assert np.array_equal(a, b, equal_nan=True), f"{where}: values differ"
        else:
            assert np.array_equal(a, b), f"{where}: values differ"
    elif isinstance(a, float) and isinstance(b, float) and np.isnan(a):
        assert np.isnan(b), f"{where}: {a} != {b}"
    else:
        assert a == b, f"{where}: {a!r} != {b!r}"


def _with_track_file(spec, demo_root):
    """The spec with its runs' tracks the demo's track files."""
    for e in spec.get("runs") or []:
        name = os.path.basename(e["path"].rstrip("/"))
        e["track"] = os.path.join(demo_root, "storm_tracks", f"demo_{name}.csv")
    for p in spec.get("parts") or []:
        _with_track_file(p, demo_root)
    return spec


MAKERS = {
    "plan": lambda ed: ed.default(),
    "xsec": lambda ed: ed.spec("xsec", 1, 2),
    "sounding": lambda ed: ed.sounding_spec(),
    "dist": lambda ed: ed.dist_spec(),
    "series": lambda ed: ed.series_spec(),
}


@pytest.mark.parametrize("kind", list(MAKERS))
def test_data_match_those_of_runs_already_open(ed, demo_root, kind):
    from atmo3d.figures import draw as figdraw
    from atmo3d.figures.render import FigureData
    ed.open(MAKERS[kind](ed))
    spec = _with_track_file(doc_now(ed), demo_root)
    mine = ed.panel_data(spec)
    fd = FigureData()  # (opens the runs itself; series computed before it returns)
    data = fd.panel_data(spec)
    assert not fd.series_pending()
    assert data and set(data) == set(mine)
    assert not any(d.get("missing") for d in data.values())
    same(mine, data)
    figdraw.draw(spec, data)  # (draws)


def test_data_are_kept(ed, demo_root, monkeypatch):
    """Drawing the same figure again (restyled) reads nothing."""
    from atmo3d.figures import spec as fg
    from atmo3d.figures.render import FigureData
    spec = _with_track_file(new_spec(ed), demo_root)
    fd = FigureData()
    fd.panel_data(spec)
    n = len(fd.cache)
    assert n

    def extract(*a, **k):
        raise AssertionError("read again")

    monkeypatch.setattr(fg, "extract", extract)
    spec["font"] = dict(spec["font"], size=float(spec["font"].get("size", 10)) + 2)
    fd.panel_data(spec)
    assert len(fd.cache) == n


def test_figure_of_parts_and_a_track_not_saved_with_it(ed, demo_root):
    """A figure of parts comes back keyed part * 1000 + panel; a run whose track
    was drawn by hand ("viewer") has none on its own."""
    from atmo3d.figures import spec as fg
    from combo import combine
    from atmo3d.figures.render import FigureData
    a = _with_track_file(new_spec(ed), demo_root)
    b = _with_track_file(new_spec(ed, "dist", 1, 1), demo_root)
    data = FigureData().panel_data(combine([a, b]))
    assert {i for i in data if i < 1000} == set(range(fg.npanels(a))) and 1000 in data
    entry = dict(a["runs"][0], track="viewer")
    fd = FigureData()
    run, _ = fd.open_run(entry["path"])
    assert fd.run_fixes(entry, run) == {}
    assert fd.open_run(entry["path"])[0] is run  # (opened once)


def _two_storms(demo_root, tmp_path, run):
    """A track file of two storms: A (the demo's track) and B (5 km east of it)."""
    from atmo3d.core import track as trk
    a = trk.load(run, os.path.join(demo_root, "storm_tracks", "demo_supercell.csv"))
    opts = dict(metric="uh", zkm=1.0, radius=5.0, smooth=1.0, kernel="box", stop=50.0)
    p = str(tmp_path / "two.csv")
    trk.save(run, a, opts, p, storm="A")
    trk.save(run, {t: dict(f, x=f["x"] + 5.0) for t, f in a.items()}, opts, p, storm="B")
    return p, a


def test_figure_runs_follow_a_named_storm(demo_root, tmp_path):
    """A run entry's "storm" picks that storm of its track file (none: the file's first;
    one the file lacks: no track, and why); templates carry it to the run they are
    applied to, and `render --storm` names it for every run (T3 of the WoFS plan)."""
    from atmo3d.figures import batch, spec as fg
    from atmo3d.figures.render import FigureData
    fd = FigureData()
    run, F = fd.open_run(os.path.join(demo_root, "demo", "supercell"))
    p, a = _two_storms(demo_root, tmp_path, run)
    e = dict(path=run.path, track=p)
    t = sorted(a)[0]
    assert fd.run_fixes(e, run)[t]["x"] == pytest.approx(a[t]["x"], abs=1e-3)
    assert fd.run_fixes(dict(e, storm="B"), run)[t]["x"] == pytest.approx(a[t]["x"] + 5,
                                                                         abs=1e-3)
    assert fd.run_fixes(dict(e, storm="Z"), run) == {}
    assert "no storm 'Z'" in fd.track_err[os.path.abspath(p)]
    assert fd.run_fixes(dict(e, storm="A"), run) and os.path.abspath(p) not in fd.track_err
    # templates: the storm of their run, given to the run they are applied to
    spec = fg.default_spec(run, F, 2)
    spec["runs"][0].update(track=p, storm="B")
    doc = fg.older_to_doc(spec, run, F, 2, p)
    tpl = fg.template(doc, "t")
    assert tpl["template"]["storm"] == "B"
    d = fg.doc_defaults(fg.from_template(tpl, run, 2), run, F, 2, p)
    assert d["runs"][0]["storm"] == "B" and "storm" not in d
    s = fg.with_defaults(fg.from_template(fg.template(spec, "t"), run, 2), run, F, 2, p)
    assert s["runs"][0]["storm"] == "B" and "storm" not in s
    assert batch.on_run(doc, False, "t", run, F)["runs"][0]["storm"] == "B"
    assert batch.with_storm(doc, "north cell")["runs"][0]["storm"] == "north_cell"
