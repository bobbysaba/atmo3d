"""Viewer layer identity, session compatibility and independent drawings."""
import json

import numpy as np
import pytest

from conftest import wait
from atmo3d_cm1.panel import _display_indices


@pytest.fixture
def layers(viewer):
    v = viewer
    v.tslider.value = 5
    assert not v.psets and v.par_duplicate.disabled and v.par_export.disabled
    v.par_at.value = "first"
    v._par_choose(box=(-12.0, -6.0, -8.0, -2.0))
    wait(lambda: v._par_added == 1)
    v.par_color.value = ""
    v.par_duplicate.clicks += 1
    v.par_rename.value = "copy"
    v.par_swatch.value = "#123456"
    v.par_alpha.value = 0.4
    v.par_width.value = 3.0
    v.par_window.value = "last"
    v.par_minutes.value = 5.0
    v.par_heads.value = False
    return v


def test_map_only_layers(layers):
    v = layers
    a, b = v.psets.values()
    assert a["id"] != b["id"] and a["set"].key == b["set"].key
    assert a["set"].name == "set 1" and b["set"].name == "copy"
    assert a["heads"] and a["window"] == "until"
    seg = v.par_seg_src.data
    copy = seg["color"] == b["color"]
    assert 0 < copy.sum() < (~copy).sum()
    assert set(seg["width"][copy]) == {3} and np.allclose(seg["alpha"][copy], 0.4)
    assert set(seg["width"][~copy]) == {1}
    assert set(v.par_head_src.data["set"]) == {"set 1"}
    v.par_visible.value = False
    assert len(v.pp_mid.data["xs"]) == 1
    v._on_par_export(None)
    np.testing.assert_array_equal(v._pexp_plan()[0].ids, a["set"].ids)
    v.par_list.value = "set 1"
    v.par_solo.value = True
    v.par_rename.value = "original"
    v.par_rename.value = "copy"
    assert v.par_rename.value == "original"
    v.par_render.value = "fade"
    state = json.loads(json.dumps(v.session_state()))
    v.apply_session(state)
    wait(lambda: v._par_added == 4)
    assert v._par_state() == state["parcels"]
    assert v.par_list.value == "original" and v.par_solo.value
    v.par_list.value = "copy"
    assert not v.par_visible.value and v.par_width.value == 3
    v.par_visible.value = True
    assert len(v.pp_mid.data["xs"]) == 1
    v.par_list.value = "original"
    v.par_solo.value = False
    assert len(v.pp_mid.data["xs"]) == 2
    v._par_drop("copy")
    assert v.psets["original"]["id"] == a["id"]
    np.testing.assert_array_equal(v.psets["original"]["set"].ids, a["set"].ids)
    v.par_remove.clicks += 1
    assert not v.psets and not v.par_exp_box.visible and v.par_remove.disabled
    assert not len(v.par_head_src.data["x"]) and not len(v.par_seg_src.data["x0"])
    assert v._fig3d is None


def test_legacy_and_invalid_ids(viewer):
    v = viewer
    legacy = dict(look=dict(width=2., alpha=0.5, heads=False, window="all"),
                  sets=[dict(name="old", ids=[2, 3], color="#abcdef"),
                        dict(name="bad", ids=[-1, v.pf.n])])
    v.apply_session(dict(parcels=legacy))
    wait(lambda: v._par_added == 1)
    assert "invalid parcel IDs" in v.par_status.object
    e = v.psets["old"]
    assert e["width"] == 2 and e["alpha"] == 0.5 and not e["heads"]
    assert e["window"] == "all" and e["visible"] and e["color"] == "#abcdef"
    assert v._par_state()["sets"][0]["ids"] == [2, 3]
    v.apply_session(dict(parcels=dict(sets=[])))
    assert not v.psets and not v.par_plot.visible


def test_section_and_scene_layers(layers):
    v = layers
    v.xs_pts = [(-14., -5.), (0., -5.)]
    v._par_xs_t = float(v.run.times[v.t])
    v._par_redraw()
    assert set(v.par_xs_src.data["width"]) == {1, 3}
    assert set(v.par_xs_head_src.data["set"]) == {"set 1"}
    v.workspace.value = "3D"
    v._set_box((-20., 5., -15., 5.))
    v.request_3d()
    wait(lambda: v._par_3d_key and v.plot3d.object is v._fig3d)
    fig = v._fig3d
    first, second = v._par_pairs[:2]
    assert first[0].line.width == 2 and second[0].line.width == 6
    assert second[0].line.color == "#123456" and second[0].opacity == 0.4
    assert len(first[0].x) > len(second[0].x) > 0
    assert len(first[1].x) and not len(second[1].x)
    v.par_solo.value = True
    assert first[0].legendgroup == v.psets["copy"]["id"] and not len(second[0].x)
    assert not len(v.par_xs_head_src.data["x"])
    v.par_remove.clicks += 1
    assert not v._par_solo and len(first[1].x) and v._fig3d is fig
    v.par_3d.value = False
    assert not len(first[0].x) and len(v.par_xs_head_src.data["x"])


def test_shared_budget():
    windows = {"long": (slice(0, 101), 100), "short": (slice(80, 101), 100),
               "off": (slice(0, 0), 100)}
    idx, thin = _display_indices(windows, 3000)
    assert thin and not len(idx["off"])
    assert sum((len(idx[k]) - 1) * 100 for k in ("long", "short")) == 3000
    assert idx["short"][0] == 80 and idx["long"][-1] == idx["short"][-1] == 100


def test_hidden_budget_and_stale_restore(layers, monkeypatch):
    v = layers
    v.par_visible.value = False
    v.par_plot_kind.value = "budget"
    wait(lambda: len(v.pp_bud["wres"].data["x"]) > 0)
    assert v.pp_fig.yaxis.axis_label.startswith("copy:")
    assert set(v.par_head_src.data["set"]) == {"set 1"}
    v.par_plot_int.value = True
    assert "integrated" in v.pp_fig.yaxis.axis_label
    state = v._par_state()
    queued = []
    monkeypatch.setattr(v.pools["par"], "submit", queued.append)
    v._put_parcels(state, lambda *args: None)
    v._par_clear()
    for job in queued:
        job()
    assert not v.psets and not v.par_plot.visible


def test_explicit_ids_require_compatible_count(viewer):
    v = viewer
    v.apply_session(dict(parcels=dict(parcel_count=v.pf.n + 1,
                                       sets=[dict(name="other", ids=[0])])))
    wait(lambda: "parcel count differs" in v.par_status.object)
    assert not v.psets and v.par_export.disabled


def test_refine_and_fixed_session(layers, tmp_path):
    v = layers
    source = v.psets["copy"]
    original = source["set"].ids.copy()
    v.par_at.value = "now"
    v.par_var.value = "w"
    v.par_vmin.value = -100.
    v.par_more.clicks += 1
    var, low, high, remove = v.par_conditions[0].objects
    var.value = "th"
    high.value = 400.
    assert low.visible and high.visible
    v.par_cap.value = 3
    v.par_sample.value = "random"
    v.par_seed.value = 11
    v.par_refine.clicks += 1
    wait(lambda: v._par_added == 3)
    remove.clicks += 1
    assert not len(v.par_conditions)
    e = v.psets[v.par_list.value]
    ps = e["set"]
    assert not ps.rule and ps.provenance["layer"] == source["id"]
    assert ps.selection["seed"] == 11 and len(ps.selection["where"]) == 2
    assert len(ps) == 3 < ps.matched and np.isin(ps.ids, original).all()
    np.testing.assert_array_equal(original, source["set"].ids)
    assert f"{ps.matched} matched before cap" in v.par_population.object
    path = tmp_path / "subset.npz"
    ps.save(path)
    loaded = type(ps).load(path)
    assert loaded.provenance == ps.provenance and loaded.matched == ps.matched
    v.par_window.value = "around"
    v.par_minutes.value = 15.
    v.par_after.value = 2.
    assert "fixed tails 65–82 min" in v.par_population.object
    assert v._par_window(e, 5100) == v._par_window(e, 4800) == slice(5, 23)
    assert v._par_window(source, 5100) != v._par_window(source, 4800)
    v._par_drop("copy")
    state = json.loads(json.dumps(v.session_state()))
    assert state["parcels"]["sets"][-1]["ids"] == ps.ids.tolist()
    v.apply_session(state)
    wait(lambda: v._par_added == 5)
    assert state["parcels"] == v._par_state()
    assert v.par_after.visible and v.par_after.value == 2.
    assert v._fig3d is None


def test_sphere_refinement_and_empty(layers):
    v = layers
    v.par_within.value = v.par_sphere.value = True
    v.par_center_z.value = 1.
    v._par_choose(-9., -5.)
    wait(lambda: v._par_added == 3)
    ps = v.psets[v.par_list.value]["set"]
    assert ps.selection["near"] == [-9., -5., 1., 2.]
    assert np.isin(ps.ids, v.psets["copy"]["set"].ids).all()
    v._par_choose(box=(100., 110., 100., 110.))
    wait(lambda: "No parcels" in v.par_status.object)
    assert len(v.psets) == 3


def test_stepping_changes_only_rolling_tails(viewer):
    v = viewer
    v.tslider.value = 5
    v._par_choose(-8., -5.)
    wait(lambda: v._par_added == 1)
    v.par_window.value = "backward"
    v.par_minutes.value = 15.
    v.par_duplicate.clicks += 1
    v.par_window.value = "last"
    v.par_width.value = 3.

    def paths(width):
        seg = v.par_seg_src.data
        return seg["x0"][seg["width"] == width]

    fixed = paths(1)
    assert len(fixed)
    np.testing.assert_array_equal(fixed, paths(3))
    v.tslider.value = 6
    np.testing.assert_array_equal(fixed, paths(1))
    assert len(paths(3)) and not np.array_equal(fixed, paths(3))
    assert v._fig3d is None


def test_scene_modes(layers, monkeypatch):
    import plotly.graph_objects as go
    from atmo3d_cm1 import panel

    v = layers
    v._fig3d = fig = go.Figure()
    v._s3 = dict(t=v.t - 1, box=(-20, 5, -15, 5), ztop=15)
    v._par_3d_traces(fig)
    v.par_render.value = "particles"
    original, (line, head) = v._par_pairs[:2]
    mid, late, mesh = v._par_effects[1]
    assert len(head.x) and not len(line.x) and not v.par_heads.value
    assert "2 sets shown" in v.par_scene_info.object
    assert f"Scene {v.run.times[v.t - 1] / 60:g} min" in v.par_drawer.title
    before = original[0].x.copy()
    v.par_render.value = "fade"
    assert len(mid.x) and len(late.x) and not len(head.x)
    assert line.opacity < mid.opacity < late.opacity == 0.4
    assert v._par_state()["sets"][1]["render"] == "fade"
    monkeypatch.setattr(panel, "MAX_PREVIEW_SEGMENTS", 10000)
    v.par_render.value = "tubes"
    assert len(mesh.i) and mesh.color == "#123456"
    assert not any(len(t.x) for t in (line, mid, late))
    np.testing.assert_equal(before, original[0].x)
    v.par_render.value = "arrows"
    assert len(mesh.i) and len(line.x)
    v.par_color.value = "z"
    assert len(mesh.intensity) == len(mesh.x)
    assert "linear-gradient" in v.par_scene_info.object
    assert sum(bool(t.line.showscale) for t, _ in v._par_pairs) == 1
    monkeypatch.setattr(panel, "MAX_PREVIEW_SEGMENTS", 1)
    v.par_render.value = "tubes"
    assert not len(mesh.x) and len(line.x) and "using lines" in v.par_scene_info.object
    v.par_3d.value = False
    assert "0 sets shown" in v.par_scene_info.object
    assert all(not len(trace.x) for trace in fig.data)


def test_scene_without_parcel_file():
    import plotly.graph_objects as go
    from atmo3d_cm1.panel import ParcelsPanel

    panel = ParcelsPanel()
    panel.pf = None
    fig = go.Figure(go.Scatter3d(x=[1], y=[2], z=[3]))
    before = fig.to_json()
    panel._par_3d_traces(fig)
    assert fig.to_json() == before


def test_scene_drawer_sync(layers):
    v = layers
    assert not v.par_drawer.visible
    v.workspace.value = "3D"
    assert v.par_drawer.visible
    controls = {w.name: w for w in v.par_drawer[1]}
    sets = controls[v.par_list.name]
    mode = controls[v.par_render.name]
    assert sets.value == "copy"
    mode.value = "particles"
    assert v.psets["copy"]["render"] == v.par_render.value == "particles"
    sets.value = "set 1"
    assert v.par_list.value == "set 1" and mode.value == "lines"
    v.par_render.value = "fade"
    assert mode.value == "fade"
    v.par_rename.value = "renamed"
    assert sets.value == "renamed"
    controls[v.par_duplicate.name].clicks += 1
    assert len(v.psets) == 3 and sets.value == v.par_list.value
    controls[v.par_remove.name].clicks += 1
    assert len(v.psets) == 2
    v.workspace.value = "Map"
    assert not v.par_drawer.visible


def test_scene_volume(viewer, monkeypatch):
    import plotly.graph_objects as go

    v = viewer
    v._fig3d = fig = go.Figure()
    fig.add_mesh3d(x=[-9., -8., -9.], y=[-5., -5., -6.], z=[1., 1., 2.])
    fig.add_scatter3d(meta="stream", x=[1.], y=[1.], z=[1.])
    fig.update_layout(scene_aspectratio=dict(x=1, y=1, z=4))
    v._s3 = dict(t=0, box=(-20, 5, -15, 5), ztop=15, stream=None)
    v._par_3d_traces(fig)
    ed = v.par_volume
    ed.card.collapsed = False
    before = v._par_state()
    ed.pick.value = True
    v.plot3d.click_data = dict(points=[dict(curveNumber=1, pointNumber=0)])
    assert ed.pick.value and not len(ed.trace.x)
    v.plot3d.click_data = dict(points=[dict(curveNumber=0, pointNumber=0, x=-9, y=-5, z=1)])
    wait(lambda: not ed.apply.disabled)
    assert len(ed.trace.x) and not v.psets and "matched" in ed.status.object
    assert ed.result.rule["z"] == [0, 2]
    ed.cancel()
    assert v._par_state() == before and not len(ed.trace.x) and ed.apply.disabled
    # Offset the frozen scene from its nearest parcel sample by ten seconds.
    times = np.array(v.run.times, float)
    times[0] = v.pf.times[0] + 10
    monkeypatch.setattr(v.run, "times", times)
    v.par_frame.value = "motion"
    v.par_fu.value = v.run.umove + 10
    v.par_fv.value = v.run.vmove - 10
    ed.center[0].value, ed.center[1].value = -8.9, -5.1
    ed.preview.clicks += 1
    wait(lambda: not ed.apply.disabled)
    assert ed.result.rule["box"] == [-11, -7, -7, -3]
    ids = ed.result.ids
    ed.apply.clicks += 1
    assert not len(ed.trace.x) and v._par_added == 1
    v.par_at.value = "first"
    v.par_z0.value, v.par_z1.value = 0., 2.
    v._par_choose(box=(-11., -7., -7., -3.))
    wait(lambda: v._par_added == 2)
    for entry in v.psets.values():
        np.testing.assert_array_equal(entry["set"].ids, ids)


def test_scene_volume_stale(viewer, monkeypatch):
    import plotly.graph_objects as go

    v = viewer
    v._fig3d = go.Figure()
    v._s3 = dict(t=0, box=(-20, 5, -15, 5), ztop=15, stream=None)
    v._par_3d_traces(v._fig3d)
    ed = v.par_volume
    ed.field.value = "@w"
    ed.preview.clicks += 1
    assert "threshold" in ed.status.object and ed.apply.disabled
    ed.threshold.value = 0.
    callbacks = []
    monkeypatch.setattr(v, "_schedule", callbacks.append)
    ed.preview.clicks += 1
    wait(lambda: callbacks)
    ed.side.value = "max"
    callbacks.pop()()
    assert ed.result is None and ed.apply.disabled and not len(ed.trace.x)


def test_scene_volume_surface_and_frame_change(viewer):
    import plotly.graph_objects as go

    v = viewer
    v._fig3d = go.Figure(go.Surface(x=[-10, -9], y=[-6, -5], z=[[1, 1], [1, 1]]))
    v._s3 = dict(t=0, box=(-20, 5, -15, 5), ztop=15, stream=None)
    v._par_3d_traces(v._fig3d)
    ed = v.par_volume
    ed.shape.value = "Cylinder"
    ed.pick.value = True
    v.plot3d.click_data = dict(points=[dict(curveNumber=0, x=-9, y=-5, z=1)])
    wait(lambda: not ed.apply.disabled)
    assert ed.result.rule["near"] == [-9, -5, 2]
    assert ed.result.rule["z"] == [0, 2]
    v.par_frame.value = "motion"
    assert ed.apply.disabled and not len(ed.trace.x)
    ed.shape.value = "Sphere"
    ed.radius.value = -1
    ed.preview.clicks += 1
    assert "positive radius" in ed.status.object and ed.apply.disabled


def test_inspect_thinned_scene_and_compare(layers, monkeypatch):
    import plotly.graph_objects as go
    from bokeh.events import Tap
    from atmo3d_cm1 import panel

    v, ins = layers, layers.inspector
    monkeypatch.setattr(panel, "MAX_3D_POINTS", 12)
    v._fig3d = fig = go.Figure()
    v._s3 = dict(stream=None, t=v.t - 1, box=(-20, 5, -15, 5), ztop=15)
    v._par_3d_traces(fig)
    v.xs_pts = [(-20., -5.), (5., -5.)]
    v._par_xs_t = float(v.run.times[v.t])
    v.par_xs_within.value = 15.
    v._par_redraw()
    assert v._par_thinned["3D"]
    line, head = v._par_pairs[0]
    a, b = v.psets.values()

    def hit(trace, k):
        p = dict(curveNumber=fig.data.index(trace), pointNumber=int(k),
                 customdata=trace.customdata[k], x=trace.x[k], y=trace.y[k], z=trace.z[k])
        v.plot3d.click_data = dict(points=[p])
        return p

    k = np.flatnonzero(np.isfinite(line.x))[-1]
    p = hit(line, k)
    original = v.pf.trajectories(a["set"])
    samples, cols = np.where(np.logical_and.reduce(
        [original[key] == p[key] for key in "xyz"]))
    assert len(cols) == 1
    pid = int(a["set"].ids[cols[0]])
    assert ins.current == (a["id"], pid)
    assert ins.time == v.pf.times[samples[0]]
    assert len(ins.scene[0][0].x) > 2
    for pair in (ins.map, ins.section, ins.history):
        assert len(pair[1].data["x"]) == 1
    assert "km" in ins.info.object and "m/s" in ins.info.object
    ins.pin(None)
    v.par_heads.value = True
    hit(v._par_pairs[1][1], 0)
    assert ins.current == (b["id"], int(v._par_pairs[1][1].text[0]))
    assert ins.pins == [(a["id"], pid)]
    v.par_rename.value = "other"
    assert "other #" in ins.info.object and len(ins.history[0].data["xs"]) == 2
    v.plot3d.click_data = dict(points=[p])
    assert ins.current[0] == b["id"]  # stale slot token
    ins.tap(Tap(v.pp_fig, x=v.pf.times[2] / 60, y=0))
    assert ins.time == v.pf.times[2]
    assert ins.cursor.location == v.pf.times[2] / 60
    col = np.searchsorted(b["set"].ids, ins.current[1])
    assert ins.map[1].data["x"][0] == original["x"][2, col]
    v.xs_pts = [(-20., 20.), (5., 20.)]
    v._par_redraw()
    assert not ins.section[1].data["x"]
    v.par_3d.value = False
    assert all(not len(t.x) for pair in ins.scene for t in pair)
    v._par_drop("other")
    assert ins.current is None and len(ins.pins) == 1
    v._par_drop("set 1")
    assert not ins.pins and not ins.map[1].data["x"]


def test_inspect_map_session_and_run(layers):
    from copy import copy
    v, ins = layers, layers.inspector
    v.par_list.value = "set 1"
    ins.map_pick.value = True
    data = v.par_head_src.data
    v._par_choose(data["x"][0], data["y"][0])
    assert len(v.psets) == 2 and ins.current[1] == data["pid"][0]
    ins.pin(None)
    state = json.loads(json.dumps(v.session_state()))
    v.apply_session(state)
    wait(lambda: v._par_added == 4)
    assert ins.state() == state["parcels"]["inspection"]
    assert v._fig3d is None
    run = copy(v.run)
    run.path += "_different"
    v.run = run
    v._reset_derived(v.pf)
    assert not ins.pins and ins.current is None and not ins.cursor.visible
    v.apply_session(state)
    wait(lambda: v._par_added == 6)
    assert not ins.pins and not ins.current


def test_missing_inspection_position(layers):
    v, ins = layers, layers.inspector
    e = v.psets["copy"]
    ins.choose(int(e["set"].ids[0]))
    tr = v.pf.trajectories(e["set"], v._par_names())
    broken = dict(tr, z=np.full_like(tr["z"], np.nan))
    ins.draw([("copy", e, broken)], v.run.times[v.t])
    assert "Missing position" in ins.info.object
    assert not ins.map[1].data["x"] and not ins.history[1].data["x"]


def test_overlapping_head_picks_and_armed_centre(layers, monkeypatch):
    import plotly.graph_objects as go

    v, ins = layers, layers.inspector
    v._fig3d = fig = go.Figure()
    v._s3 = dict(stream=None, t=v.t, box=(-20, 5, -15, 5), ztop=15)
    v._par_3d_traces(fig)
    v.par_heads.value = True
    a, b = v._par_pairs[:2]
    pid = int(a[1].text[0])
    assert pid == int(b[1].text[0])
    first, second = (dict(points=[dict(curveNumber=fig.data.index(h), pointNumber=0)])
                     for _, h in (a, b))
    v.plot3d.click_data = first
    ins.pin(None)
    v.par_volume.pick.value = True
    monkeypatch.setattr(v.par_volume, "_preview", lambda: None)
    v.plot3d.click_data = second
    assert not v.par_volume.pick.value
    assert ins.current == ins.pins[0] == (v.psets["set 1"]["id"], pid)
    v.plot3d.click_data = second
    assert ins.current == (v.psets["copy"]["id"], pid)
    assert len(ins.scene) == 2
    v.par_visible.value = False
    assert len(ins.map[1].data["x"]) == 1 and "hidden" in ins.info.object
    assert not len(ins.scene[1][1].x)
    v.par_visible.value = True
    assert len(ins.map[1].data["x"]) == 2


@pytest.fixture
def playback_scene(layers):
    import plotly.graph_objects as go

    v = layers
    v._fig3d = fig = go.Figure()
    fig.update_layout(scene=dict(xaxis_range=[-20, 5], yaxis_range=[-15, 5],
                                 zaxis_range=[0, 15], aspectratio=dict(x=1, y=.8, z=1.2)))
    v._s3 = dict(t=v.t, box=(-20, 5, -15, 5), ztop=15, stream=None)
    v._par_3d_traces(fig)
    v._par_redraw()
    return v


def test_playback_clock(playback_scene, monkeypatch):
    from types import SimpleNamespace
    import panel as pn

    v = playback_scene
    clock = v.playback
    callbacks = []

    def timer(callback, period):
        callbacks.append(callback)
        return SimpleNamespace(period=period, stop=lambda: None)

    monkeypatch.setattr(pn.state, "add_periodic_callback", timer)
    before = np.array(v._par_pairs[0][1].x)
    clock.play.clicks += 1
    clock.speed.value = 4
    assert clock.timer.period == 250
    clock.sent.value = "2"
    clock.painted.value = "1"
    callbacks[0]()
    assert clock.time == 4800  # the browser has not painted this frame yet
    clock.painted.value = "2"
    callbacks[0]()
    assert clock.time == 4860 and v.t == v._s3["t"] == 5
    assert "Scene 80 min · Frozen · Parcels 81 min" in v.par_scene_info.object
    assert not np.array_equal(before, v._par_pairs[0][1].x)
    clock.play.clicks += 1
    callbacks[0]()
    assert clock.time == 4860
    clock.toggle(None)
    clock.slider.value = 74.5
    callbacks[1]()
    assert clock.timer is None and clock.time == 4470
    clock.step(-1)
    assert clock.time == 4440
    clock.step(1)
    assert clock.time == 4500
    clock.reset()
    np.testing.assert_array_equal(before, v._par_pairs[0][1].x)


def test_evolving_scrub(playback_scene, monkeypatch):
    v = playback_scene
    clock = v.playback
    jobs = []
    monkeypatch.setattr(v.pools["3d"], "submit", lambda fn, spec, gen: jobs.append((spec["t"], gen)))
    monkeypatch.setattr(v, "_refresh_panels", lambda: None)
    clock.mode.value = "Evolving"
    clock.slider.value = 74
    assert clock.time == 4500 and v.t == 4
    clock.slider.value = 66
    assert clock.time == 3900 and v.t == 2
    assert [t for t, g in jobs] == [4, 2]
    v._apply_3d(None, jobs[0][1])
    assert v._s3["t"] == 5 and clock.pending == jobs[-1][1]
    clock.mode.value = "Frozen"
    v._apply_3d(None, jobs[-1][1])
    assert clock.pending is None and clock.time == 3900 and v._s3["t"] == 5


def test_follow_offsets(playback_scene):
    v = playback_scene
    clock = v.playback
    clock.follow.value = "Inspected parcel"
    assert clock.status.object == "Tracking suspended"
    v.inspector.choose(int(v._par_pairs[0][1].text[0]))
    assert clock.status.object == "Tracking"
    for mode in ("pan", "orbit", "turntable", "zoom"):
        v.v3_drag.value = mode
        v._cam_live = dict(eye=dict(x=1.7, y=-1.6, z=.7), center=dict(x=.1, y=.1, z=0))
        clock.step(-1)
        cam = v._cam_live
        assert cam["center"]["x"] != .1
        np.testing.assert_allclose([cam["eye"][a] - cam["center"][a] for a in "xyz"],
                                   [1.6, -1.7, .7])
    clock.follow.value = "Active set centroid"
    v.par_visible.value = False
    before = v._cam_live
    clock.step(-1)
    assert clock.status.object == "Tracking suspended" and v._cam_live == before


def test_evolving_play_waits_for_fields(layers, monkeypatch):
    from types import SimpleNamespace
    import panel as pn

    v = layers
    v.workspace.value = "3D"
    v._set_box((-20., 5., -15., 5.))
    v.request_3d()
    wait(lambda: v._par_3d_key and v.plot3d.object is v._fig3d)
    clock = v.playback
    clock.follow.value = "Active set centroid"
    clock.mode.value = "Evolving"
    monkeypatch.setattr(pn.state, "add_periodic_callback",
                        lambda fn, period: SimpleNamespace(tick=fn, stop=lambda: None))
    clock.toggle(None)
    wait(lambda: clock.pending is None and v.plot3d.object is v._fig3d)
    tick = clock.timer.tick
    tick()
    assert v.t == 6
    if clock.pending is not None:
        tick()
        assert v.t == 6
    wait(lambda: clock.pending is None and v._s3["t"] == 6 and
         v.plot3d.object is v._fig3d and "Evolving · Parcels 85 min" in v.par_scene_info.object)
    assert v._cam_live and clock.time == v.run.times[6]
    clock.pause()
    tick()
    assert v.t == 6
    v.tslider.value = 5
    assert clock.time is None


def test_parcel_field_pickers(viewer):
    from atmo3d.viewer.fieldmenu import FieldSelect

    v = viewer
    for picker in (v.par_var, v.par_color, v.par_plot_x, v.par_plot_y,
                   v.analysis.variable, v.analysis.response, v.par_volume.field):
        assert isinstance(picker, FieldSelect)
        assert picker.value in picker.options.values()
    assert v.analysis.variable.tree == v.analysis.response.tree == v.par_plot_y.tree
    assert v.par_volume.field.value == v.par_var.value == ""


def test_event_subset_archive_session(layers, tmp_path):
    from zipfile import ZipFile
    import pandas as pd

    v = layers
    a = v.analysis
    a.run.clicks += 1
    wait(lambda: not a.download.disabled)
    assert a.result is not None, a.status.object
    with ZipFile(a.archive()) as z:
        meta = json.loads(z.read("metadata.json"))
        assert meta["unit"] == "km" and meta["crossed"] > 0
        table = pd.read_csv(z.open("parcels.csv"))
        aligned = pd.read_csv(z.open("composite.csv"))
        assert aligned.eligible.max() <= meta["crossed"]
        rates = pd.read_csv(z.open("budgets.csv"))
        assert set(rates.group) == set(v.psets)
        assert (rates.eligible <= rates["size"]).all()
    ids = table.parcel[table.first_s.notna()].to_numpy() - 1
    a.keep.clicks += 1
    name = v.par_list.value
    state = json.loads(json.dumps(v.session_state()))
    v.apply_session(state)
    wait(lambda: v._par_added == 6)
    ps = v.psets[name]["set"]
    assert not ps.rule and ps.provenance["event"] == meta
    np.testing.assert_array_equal(ps.ids, ids)
    assert v._fig3d is None
    import netCDF4
    from atmo3d_cm1 import parcels as P

    path = str(tmp_path / "events.nc")
    P.export_set(v.pf, ps, path, ["w"])
    with netCDF4.Dataset(path) as ds:
        np.testing.assert_array_equal(ds["parcel"][:], ids + 1)
        assert json.loads(ds.atmo3d_provenance)["event"] == meta


def test_events_stale_and_no_budget(layers, monkeypatch):
    v = layers
    a = v.analysis
    callbacks = []
    monkeypatch.setattr(v, "_schedule", callbacks.append)
    monkeypatch.setattr(v.pf, "has_budget", lambda: False)
    a.run.clicks += 1
    wait(lambda: callbacks)
    a.level.value = 1000.
    callbacks.pop()()
    assert a.result is None and a.download.disabled
    a.run.clicks += 1
    wait(lambda: callbacks)
    callbacks.pop()()
    assert a.result[3] is None and a.keep.disabled
    assert not a.result[2].eligible.any()
    assert not a.download.disabled


def test_inspection_card(layers):
    from bokeh.events import Tap
    v, ins = layers, layers.inspector
    a, b = v.psets.values()
    ins.choose(int(a["set"].ids[0]), a["id"])
    assert not ins.card.visible  # (the map workspace)
    v.workspace.value = "3D"
    assert ins.card.visible and ins.card_pin.visible
    assert len(ins.card_src.data["xs"]) == 1 and "w" in ins.card_fig.yaxis[0].axis_label
    ins.pin(None)
    assert ins.card_pin.icon == "pinned-off"
    ins.choose(int(b["set"].ids[1]), b["id"])
    assert len(ins.card_src.data["xs"]) == 2 and "2 parcels" in ins.card_info.object
    ins.var.value = "z"
    np.testing.assert_array_equal(ins.card_src.data["ys"][0], ins.card_src.data["zs"][0])
    ins.card_fig._trigger_event(Tap(ins.card_fig, x=v.pf.times[2] / 60, y=0))
    assert ins.time == v.pf.times[2] and ins.card_now.location == v.pf.times[2] / 60
    v.sl_card.visible = True
    assert ins.card.styles["bottom"] != "12px"
    ins.clear()
    assert not ins.card.visible and not len(ins.card_src.data["xs"])
