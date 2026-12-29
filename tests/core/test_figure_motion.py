"""What moves with an animation's time: series that grow, parcels followed, time markers; and
colorbars and styles that sort themselves out."""
from types import SimpleNamespace

import numpy as np
import pytest

from atmo3d.figures import draw as figdraw, spec as fg
from atmo3d.figures.choices import STORM_CENTRE
from atmo3d.figures.spec import arrays, templates


def doc_of(*panels, layers=None, style=None):
    return dict(version=3, size=[6.0, 4.0], runs=[dict(id="r0", path="/a"), dict(id="r1", path="/b", t0_min=10.0)],
                style=style or {}, kinds={}, layers=layers or {}, sections={}, annotations=[],
                grid=dict(rows=1, cols=len(panels)),
                panels=[dict(p, id=i + 1, cell=[0, i, 1, 1]) for i, p in enumerate(panels)])


def test_series_grow_to_the_figures_time():
    line = dict(kind="line", opts=dict(ts=dict(grow=True)), layers=[
        dict(label="a", runs=["r0"]), dict(label="b", runs=["r1"], t0_min=5.0), dict(label="c", source="table", t0_min=5.0)])
    doc = doc_of(dict(kind="plan", run="r0", time_s=1800.0, layers=[]), line)
    d = dict(nlines=3, S0_e=0, S0_r=0, S1_e=1, S1_r=1, S2_e=2, S2_r=-1)
    fg.grow_series(figdraw.resolve(doc), data := {1: {}, 2: d})
    # Run b's minute 40 is a's 30 (their zeros are lined up); its own 5 min shift comes off.
    assert [data[2][f"S{n}_now"] for n in range(3)] == [30.0, 25.0, 30.0]
    alone = dict(d)
    alone = {k: v for k, v in alone.items() if not k.endswith("_now")}
    fg.grow_series(figdraw.resolve(doc_of(line)), {1: alone})
    assert "S0_now" not in alone


def test_a_growing_line_keeps_its_axes():
    from matplotlib.figure import Figure
    t, v = np.arange(5.0), np.array([0.0, 1.0, 2.0, 50.0, 3.0])
    spec = dict(kind="line", series=[dict(label="a", units="m/s")], runs=[{}], ts=dict(mark="max"))
    ax = Figure().subplots()
    figdraw.lines._lines(ax, dict(nlines=1, S0_t=t, S0_v=v, S0_e=0, S0_r=0, S0_label="a", S0_now=2.0), spec, 10)
    assert np.isfinite(ax.lines[0].get_ydata()).sum() == 3 and ax.get_ylim()[1] > 50
    assert ax.lines[1].get_ydata()[0] == 2.0  # (the extreme so far)


class Parcels:
    """Two parcels moving 1 km a minute, one of them across a periodic edge at 100 km."""
    POS = ("x", "y", "z")
    times = np.arange(0.0, 601.0, 60.0)
    x = (np.array([98.0, 94.0]) + np.arange(11.0)[:, None]) % 100.0

    def for_run(self, run):
        return self

    def chosen(self, pf, rule, ids, name):
        return ids or []

    def period(self, run):
        return 100.0, None

    def trajectories(self, ps, names):
        return dict(x=self.x, y=np.ones_like(self.x), z=self.x * 0 + 2.0)

    def heads(self, pf, tr, ts, interp, per):
        i = int(round(ts / 60.0))
        return [tr[k][i] if i < 11 else np.full(2, np.nan) for k in "xyz"]


def test_a_view_follows_parcels(monkeypatch):
    monkeypatch.setattr(arrays, "P", Parcels())
    run = SimpleNamespace(times=np.array([0.0, 180.0, 6000.0]))
    spec = dict(centre=dict(name="up", rule=None, ids=[1, 2]))
    x, y = arrays.view_center(run, spec, {}, 1)
    assert (x % 100.0, y) == pytest.approx((99.0, 1.0))
    assert arrays.view_center(run, spec, {2: (1.0, 2.0)}, 2) is None  # (gone: not the storm instead)
    assert arrays.view_center(run, dict(centre=dict(STORM_CENTRE)), {2: (1.0, 2.0)}, 2) == (1.0, 2.0)
    sc = dict(fg.scene3d_of({}), follow="parcels", centre=spec["centre"], t0_s=0.0)
    assert arrays.scene_shift(run, sc, {}, 1)[1] == 0.0
    assert arrays.scene_shift(run, sc, {}, 1)[0] % 100.0 == pytest.approx(3.0)


def test_time_markers_stay_put(monkeypatch):
    P = Parcels()
    monkeypatch.setattr(arrays, "P", P)
    tr, out = P.trajectories(None, None), {}
    marks = lambda sl, every: arrays._time_marks(P, tr, sl, dict(mark_every=every), None, out)  # noqa: E731
    assert sorted(set(marks(slice(0, 11), 5)[3])) == [0.0, 5.0, 10.0]
    assert sorted(set(marks(slice(2, 8), 5)[3])) == [5.0]
    assert marks(slice(0, 11), None) is None and marks(slice(0, 0), 5) is None and not out
    monkeypatch.setattr(arrays, "MAX_TIME_MARKS", 3)
    assert marks(slice(0, 11), 5) is None and "no time markers" in out["notes"]


def test_automatic_colorbars():
    fill = dict(type="fill", on=True, field="dbz", cmap="viridis", vmin=0.0, vmax=70.0, units="dBZ", cbar_label="")
    plan = lambda **k: dict(kind="plan", run="r0", time_s=0.0, layers=[dict(fill, **k)])  # noqa: E731
    doc = doc_of(plan(), plan(field="w"), plan(cbar_label="Reflectivity"), plan(vmax=60.0),
                 style=dict(colorbar=dict(mode="auto")))
    bars = figdraw.bar_members(figdraw.upgrade(doc)[0])
    assert bars == {1: [1, 3], 2: [2], 3: [1, 3], 4: [4]}


def test_a_style_of_your_own(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "styles_dir", lambda: str(tmp_path))
    doc = doc_of(dict(kind="plan", run="r0", time_s=0.0, title="mine", layers=[]), style=dict(
        font=dict(size=13.0), letters=dict(fmt="({a})"), time_label=dict(size=9.0, t0_min=30.0), colorbar=dict(mode="each", pad=0.1)))
    doc["kinds"] = dict(plan=dict(axes=dict(frame_lw=2.0, xlabel="x")))
    path = templates.save_style(doc, "My talk")
    assert list(templates.list_styles()) == ["My talk"] and "mine" not in open(path, encoding="utf-8").read()
    other = doc_of(dict(kind="line", layers=[]), style=dict(time_label=dict(t0_min=5.0), colorbar=dict(mode="auto")))
    other["kinds"] = dict(line=dict(axes=dict(xlabel="time (min)")))
    new = fg.doc_style(other, templates.load_style("My talk"))
    assert new["style"]["font"]["size"] == 13.0 and new["style"]["time_label"] == dict(t0_min=5.0, size=9.0)
    assert new["style"]["colorbar"] == dict(mode="auto", pad=0.1) and new["panels"] == other["panels"]
    assert new["kinds"]["line"]["axes"] == dict(xlabel="time (min)", frame_lw=2.0) and new["size"] == other["size"]
    with pytest.raises(ValueError):
        templates.load_style("none")
