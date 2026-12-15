"""Statistical marks use the scalar samples plotted for each frame."""
import runpy

import numpy as np
import pytest
from matplotlib.offsetbox import AnchoredText

from atmo3d.figures import draw, spec as fg
from conftest import new_spec, render


def test_window_mask_ties_and_threshold():
    values = np.ma.array([[999, 4, 4], [-999, 2, 0]], mask=[[1, 0, 0], [1, 0, 0]])
    d = dict(L0=values, x=[0, 1, 2], y=[5, 6], xlim=[2, 0], ylim=[5, 6])
    lay = dict(type="fill", mask_below=0)
    stats = draw.panel_statistics(d, 0, lay, "all")
    assert stats["max"] == (4, 1, 5)
    assert stats["min"] == (2, 1, 6)
    assert stats["mean"][0] == pytest.approx(10 / 3)
    assert stats["median"] == (4, None, None)
    assert values[1, 2] == 0
    d["L0_cx"] = [0, 1, 3]
    d["L0_cy"] = [4, 6]
    assert draw.panel_statistics(d, 0, lay, "max") == {"max": (2, 1, 6)}
    assert not draw.panel_statistics(d, 0, dict(type="shade", threshold=3), "both")


def test_log_ground_and_invalid_coordinates():
    d = dict(x=[0, 1, np.nan], y=[0, 1], L0=[[9, -8, 99], [2, np.inf, 99]], ground=[1, 0, 0])
    stats = draw.panel_statistics(d, 0, dict(type="fill", scale="log"), "both")
    assert stats["min"] == stats["max"] == (2, 0, 1)


def document(ed):
    doc = fg.to_doc(new_spec(ed, "plan", 1, 1))
    doc["style"]["extremes"].update(on=True, what="max", format=".2f", beside=True)
    doc["export"].update(dpi=80, format="png")
    return doc


def label(fig):
    ax = fig._cv_axes[0]
    a, = [t for t in ax.texts if t.get_text().startswith("max ")]
    return a.get_text(), a.xy


def test_frame_and_script(ed, tmp_path):
    doc = document(ed)
    _, data, fig = render(ed, doc)
    first = label(fig)
    second_doc = fg.shift_times(doc, 300)
    _, data, fig = render(ed, second_doc)
    second = label(fig)
    assert first[0] != second[0] and first[1] != second[1]
    source = fig._cv_axes[0]._cv_stat_source
    assert f"t = {data[0]['time_s']/60:g} min" in source and "km" in source
    a = np.ma.array(data[0]["L0"], copy=True)
    a[0, 0] = 1e6
    a[0, 0] = np.ma.masked
    data[0]["L0"] = a
    expected = label(draw.draw(second_doc, data))
    paths = fg.save_bundle(second_doc, data, str(tmp_path / "stats"))
    rerun = runpy.run_path(paths["script"], run_name="__main__")
    assert np.isnan(rerun["data"][0]["L0"][0, 0])
    assert label(rerun["fig"]) == expected


def test_missing_source_and_masked_panel(ed):
    doc = document(ed)
    data = ed.panel_data(doc)
    for source in ("removed", -1):
        doc["style"]["extremes"]["layer"] = source
        if source == -1:
            data[0] = dict(data[0], L0=np.ma.masked_all_like(data[0]["L0"]))
        ax = draw.draw(doc, data)._cv_axes[0]
        assert "Statistics unavailable" in [a.txt.get_text() for a in ax.artists
                                            if isinstance(a, AnchoredText)]
        assert not any(t.get_text().startswith("max ") for t in ax.texts)


def test_hidden_layer_never_substitutes_a_different_field():
    layers = [dict(type="fill", on=False), dict(type="contour")]
    assert draw.extremes_layer(dict(layer=0), layers) is None
    assert draw.extremes_layer({}, layers) == 1


def test_marks_drawer_and_preview_source(two_plans):
    import panel as pn
    from conftest import at_tool

    sh = two_plans
    doc = document(sh.ed)
    sh.open_doc(doc)
    fr = at_tool(sh, "marks", "figure")
    assert sh.stat_sources in fr.body.select(pn.pane.HTML)
    assert sh.stat_sources.visible
    assert "km" in sh.stat_sources.object and "t = " in sh.stat_sources.object
    assert "Layer 1" in sh.stat_sources.object
    controls = fr.body.select(pn.widgets.Select)
    show = next(w for w in controls if w.name == "Show" and "Mean" in w.options)
    show.value = "mean"
    assert sh.doc["style"]["extremes"]["what"] == "mean"
    sh.undo()
    assert sh.doc["style"]["extremes"]["what"] == "max"


def test_animation_recomputes_marks(ed, tmp_path, monkeypatch):
    from atmo3d.figures.draw import figure
    from conftest import txt

    doc = document(ed)
    frames = []
    original = figure._extremes

    def record(ax, d, spec, layers, fs):
        original(ax, d, spec, layers, fs)
        mark, = [t for t in ax.texts if t.get_text().startswith("max ")]
        frames.append((d["time_s"], (mark.get_text(), mark.xy)))

    monkeypatch.setattr(figure, "_extremes", record)
    # Observe the actual artists in this process instead of a worker.
    monkeypatch.setattr(ed, "_anim_pool", lambda *_: (None, 1))
    ed._anim_job(ed._anim_gen, doc, [0, 300], str(tmp_path / "marks"),
                 dict(fps=5.0, dpi=40, loop=True, frames=True))
    assert "Saved" in txt(ed.an_msg.object), ed.an_msg.object
    marks = dict(frames)
    assert len(marks) == 2
    a, b = marks.values()
    assert a[0] != b[0] and a[1] != b[1]


def test_source_time_override_and_summary(ed):
    doc = document(ed)
    panel = doc["panels"][0]
    layer = doc["layers"][panel["layers"][0]["ref"]]
    layer.update(time_s=3900.0, z=2.0)
    doc["style"]["extremes"].update(what="all", beside=False, format=".1f")
    _, data, fig = render(ed, doc)
    ax = fig._cv_axes[0]
    assert data[0]["time_s"] != 3900
    assert "t = 65 min" in ax._cv_stat_source and "2 km" in ax._cv_stat_source
    summaries = [a.txt.get_text() for a in ax.artists if isinstance(a, AnchoredText)]
    summary, = [text for text in summaries if "median" in text]
    stats = draw.panel_statistics(data[0], 0, layer, "all")
    for name in ("max", "min", "mean", "median"):
        assert f"{name} {stats[name][0]:.1f}" in summary
