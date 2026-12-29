"""Storm tracking (core/track.py): automatic (nearest core / whole domain), a chosen time window,
hand-placed fixes, files made by hand.  Truth = the demo's storm_tracks CSV."""
import os

import numpy as np
import pytest

from atmo3d.core import track as trk


def truth(demo_root, run):
    return trk.load(run, os.path.join(demo_root, "storm_tracks", "demo_supercell.csv"))


def steps(fixes):
    ts = sorted(fixes)
    return [np.hypot(fixes[b]["x"] - fixes[a]["x"], fixes[b]["y"] - fixes[a]["y"])
            for a, b in zip(ts, ts[1:])]


def test_uh_metric_peaks_at_the_storm(reg, demo_root):
    run, _ = reg.get()
    uh, _ = trk.metric_field(run, 4, "uh")
    j, i = np.unravel_index(np.argmax(uh), uh.shape)
    ref = truth(demo_root, run)[4]
    assert uh.max() > 100
    assert np.hypot(run.xh[i] - ref["x"], run.yh[j] - ref["y"]) < 2.0


@pytest.fixture
def run(reg):
    return reg.get()[0]


def options(**more):
    return dict(dict(metric="w", zkm=1.0, radius=10.0, smooth=1.0, kernel="box", stop=5.0,
                     snap=True, nearest=True, whole=False, fix="peak", cutoff=50.0), **more)


def off(fixes, ref):
    """The farthest a fix is from the true storm (km)."""
    return max(np.hypot(f["x"] - ref[t]["x"], f["y"] - ref[t]["y"]) for t, f in fixes.items())


def test_snap_without_weighting_finds_the_maximum(run):
    o = options(nearest=False)
    f, _ = trk.metric_field(run, 4, o["metric"], o["zkm"])
    j, i = np.unravel_index(np.nanargmax(f), f.shape)
    fx = trk.place(run, 4, run.xh[i] + 2.0, run.yh[j] + 2.0, o)
    assert abs(fx["x"] - run.xh[i]) < 1.5 and abs(fx["y"] - run.yh[j]) < 1.5
    assert fx["source"] == "manual"


def test_track_follows_the_storm(run, demo_root):
    ref, o = truth(demo_root, run), options()
    fixes = trk.track(run, 4, ref[4]["x"] + 1.0, ref[4]["y"] - 1.0, o)
    assert sorted(fixes) == sorted(ref) and off(fixes, ref) < 1.5
    assert {f["source"] for f in fixes.values()} <= {"auto", "click"}
    u, v = np.mean(list(trk.motion(run, fixes).values()), axis=0)
    assert abs(u - 15.0) < 1.5 and abs(v - 3.0) < 1.5
    lines = trk.to_text(run, fixes, o).split("\n")
    assert lines[0] == "# atmo3d mesocyclone track"
    assert sum(1 for ln in lines if ln and not ln.startswith("#")) == len(fixes) + 1


def test_whole_domain_search(run):
    fixes = trk.track(run, 4, None, None, options(whole=True))
    assert len(fixes) == 9 and max(steps(fixes)) < 2.0


def test_pressure_low(reg, run, demo_root):
    F = reg.get()[1]
    ref, o = truth(demo_root, run), options(metric="pmin", stop=-0.5)
    fixes = trk.track(run, 4, ref[4]["x"], ref[4]["y"], o, fields=F)
    assert sorted(fixes) == sorted(ref) and off(fixes, ref) < 2.0
    assert all(f["value"] < 0 for f in fixes.values())
    assert "minimum of p′" in trk.to_text(run, fixes, o, fields=F)
    # any field, at its minimum, matches the preset
    any_ = options(metric="field", field="prspert", sense="min", stop=None)
    at = (4, ref[4]["x"] + 1, ref[4]["y"])
    a, b = trk.place(run, *at, o, fields=F), trk.place(run, *at, any_, fields=F)
    assert (a["x"], a["y"], a["value"]) == (b["x"], b["y"], b["value"])
    assert trk.column(any_) == "min_prspert_1km"


def test_centroid_fix_and_time_window(run, demo_root):
    ref, o = truth(demo_root, run), options(fix="centroid", t_from=2, t_to=6)
    fixes = trk.track(run, 4, ref[4]["x"], ref[4]["y"], o)
    assert sorted(fixes) == [2, 3, 4, 5, 6] and off(fixes, ref) < 2.0
    # a centroid is not tied to grid points
    assert any(f["x"] not in run.xh for f in fixes.values())
    head = trk.to_text(run, fixes, o)
    assert "centroid" in head and f"{run.time_label(2)} – {run.time_label(6)}" in head


def test_load_ground_relative_hms_file(run, tmp_path):
    p = tmp_path / "hand.txt"
    rows = ["# hand-made", "time_hms x_ground_km y_ground_km"]
    for t in (2, 3):
        s = run.times[t]
        rows.append(f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:00 "
                    f"{5 + run.umove * s / 1000:.3f} {-2 + run.vmove * s / 1000:.3f}")
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    fixes = trk.load(run, str(p))
    assert sorted(fixes) == [2, 3]
    assert all(abs(f["x"] - 5) < 1e-3 and abs(f["y"] + 2) < 1e-3 and f["source"] == "loaded"
               for f in fixes.values())
