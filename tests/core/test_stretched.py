"""A run on a stretched horizontal grid (CM1's stretch_x / stretch_y: fine cells in the
middle, wider ones out to the edges): positions and grid indices on the real xh / yh,
the zoomed map's window, sections, the 3D view's sampling, swath shifts, and the service on
such a run."""
import numpy as np
import pytest

import synthetic
from atmo3d.api.maps import window
from atmo3d.core import render, swath, volume3d
from api_demo import unpack


@pytest.fixture(scope="module")
def stretched(tmp_path_factory):
    """(run, Fields) of the demo supercell written on synthetic.stretched_xf."""
    from atmo3d.registry import Registry
    path = str(tmp_path_factory.mktemp("stretched") / "supercell_stretched")
    synthetic.STRETCH = True
    try:
        synthetic.write_run(path, **synthetic.RUNS["supercell"])
    finally:
        synthetic.STRETCH = False
    reg = Registry(path, 4, 2)
    run, F = reg.get()
    yield reg, run, F


def test_the_grid_is_stretched(stretched, reg):
    _, run, _ = stretched
    assert run.stretched and run.dx_min == pytest.approx(250.0)
    assert run.dx > 2 * run.dx_min  # (the mean: what the map used to place cells by)
    assert "stretched" in run.spacing_label
    demo, _ = reg.get()
    assert not demo.stretched and demo.spacing_label == f"{demo.dx:.0f} m"


def test_positions_and_indices(stretched, reg):
    _, run, _ = stretched
    np.testing.assert_allclose(run.fi(run.xh), np.arange(run.ni), atol=1e-9)
    x = np.array([-29.0, -5.3, 0.1, 7.77, 25.0])
    np.testing.assert_allclose(run.x_at(run.fi(x)), x, atol=1e-9)
    for xv in (-20.0, -0.4, 0.13, 3.04, 22.0):  # (nearest point; none halfway)
        i, _ = run.ij(xv, 0.0)
        assert i == int(np.argmin(np.abs(run.xh - xv)))
    e = run.x_edges
    assert e.size == run.ni + 1 and np.all(np.diff(e) > 0)
    assert e[0] == pytest.approx(synthetic.stretched_xf()[0])
    assert run.spacing_at(0.1, 0.1) == pytest.approx((0.25, 0.25))
    assert run.spacing_at(28.0, 0.1)[0] > 2.0
    # past the ends: at the end spacing
    assert float(run.fi(run.xh[-1] + (run.xh[-1] - run.xh[-2]))) == pytest.approx(run.ni)
    demo, _ = reg.get()  # (a uniform grid: as (x - xh[0]) / dx)
    np.testing.assert_allclose(demo.fi(x), (x - demo.xh[0]) / (demo.dx / 1000.0), atol=1e-9)


def test_zoomed_map_window_covers_the_view(stretched):
    """The bug: zoomed in near the middle, the window (cells counted at the mean spacing)
    held a fraction of the view, drawn as a small box around the origin."""
    _, run, _ = stretched
    view = (-1.5, 1.5, -0.5, 0.5)
    i0, i1, j0, j1, s = window(run.xh, run.yh, view, 900)
    assert s == 1
    assert run.xh[i0] < view[0] and run.xh[i1 - 1] > view[1]
    assert run.yh[j0] < view[2] and run.yh[j1 - 1] > view[3]
    assert i1 - i0 <= 3.0 / 0.25 + 6  # (no more than the view's cells and the margin)


def test_section_and_3d_sample_where_the_points_are(stretched):
    _, run, _ = stretched
    s, fi, fj, _ = render.section_coords(run, (-20.0, -3.0), (25.0, 4.0))
    L = np.hypot(45.0, 7.0)
    np.testing.assert_allclose(run.x_at(fi), -20.0 + 45.0 * s / L, atol=1e-9)
    np.testing.assert_allclose(run.y_at(fj), -3.0 + 7.0 * s / L, atol=1e-9)
    assert s.size >= L / 0.25  # (as fine as the finest cells)
    vol = np.broadcast_to(run.xh[None, None, :], (run.nk, run.nj, run.ni))
    xs = np.array([-25.0, -4.4, 0.3, 18.0])
    got = volume3d.sample_points(run, np.ascontiguousarray(vol), xs, np.zeros(4),
                                 np.full(4, 1.0))
    np.testing.assert_allclose(got, xs, atol=1e-6)  # (linear between the points)


def test_swath_shift_in_cells_where_the_storm_is(stretched):
    _, run, _ = stretched
    red = dict(op="composite")
    out = swath.shifts(run, red, [0, 1], 0, centers={0: (0.0, 0.0), 1: (1.0, -0.5)})
    assert out[1] == (4, -2)  # (1 km and 0.5 km in 0.25 km cells)


def _fine_run():
    """A run object on a grid like a 2 m LES nest: 400 cells of 2 m in the middle, then
    100 each side going 2 to 5 m, then 150 each side stretching out to 1 km (km, float32
    as CM1 writes xh / xf)."""
    from atmo3d.core.run import Run
    w = np.concatenate([np.geomspace(1.0, 0.005, 150), np.linspace(0.005, 0.002, 100),
                        np.full(400, 0.002), np.linspace(0.002, 0.005, 100),
                        np.geomspace(0.005, 1.0, 150)])
    xf = np.concatenate([[0.0], np.cumsum(w)])
    xf = (xf - 0.5 * xf[-1]).astype(np.float32).astype(np.float64)
    run = Run.__new__(Run)
    run.xf = run.yf = xf
    run.xh = run.yh = 0.5 * (xf[1:] + xf[:-1])
    run.z, run.zf = np.array([0.1, 0.3]), np.array([0.0, 0.2, 0.4])
    run._grid_done()
    return run


def test_metre_scale_cells():
    """2 m cells: a view tens of metres across gets its cells."""
    run = _fine_run()
    assert run.stretched and run.dx_min == pytest.approx(2.0, rel=1e-3)
    view = (-0.03, 0.03, -0.01, 0.01)  # (60 m by 20 m)
    win = window(run.xh, run.yh, view, 900)
    i0, i1, j0, j1, s = win
    assert s == 1 and run.xh[i0] < -0.03 and run.xh[i1 - 1] > 0.03
    assert i1 - i0 <= 60 / 2 + 6
    # positions back and forth to well under a millimetre
    xs = np.linspace(-0.5, 0.5, 997)
    np.testing.assert_allclose(run.x_at(run.fi(xs)), xs, atol=1e-9)
    i, _ = run.ij(0.0011, 0.0)  # (nearest point, metres apart)
    assert i == int(np.argmin(np.abs(run.xh - 0.0011)))


def test_the_service_places_a_stretched_run(stretched):
    """Zoomed in, the browser gets the run's own faces around the view; the 3D layers,
    streamlines and tracking are offered; whole-cell shifts are not."""
    from fastapi.testclient import TestClient

    from atmo3d.api import create_app
    _, run, _ = stretched
    client = TestClient(create_app(run.path, 1.0, 1))
    info = client.get("/api/run").json()
    assert not info["uniform_grid"] and info["scene_layers"] and info["streamlines"] and info["track_metrics"]
    q = dict(t=1, source=info["source"], fill=info["fill"], view="-1.5,1.5,-0.5,0.5")
    r = client.get("/api/map", params=q)
    assert r.status_code == 200, r.text
    head, a = unpack(r.content)
    i0, i1 = head["window"]["i0"], head["window"]["i1"]
    np.testing.assert_allclose(a["xf"], run.xf[i0:i1 + 1], atol=1e-5)
    assert a["xf"][0] <= -1.5 and a["xf"][-1] >= 1.5
    q = dict(t=1, source=info["source"], mode="scene", contour=info["contour"], levels="5",
             arrows=info["wind_frames"][0])
    r = client.get("/api/map", params=q)
    assert r.status_code == 200, r.text
    assert unpack(r.content)[1]["arrows"].size
