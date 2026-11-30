"""The 3D scene's volume layer (core.volume3d: VOLUME, volume_axes, grid_volume,
volume_layer, volume_trace; figures/draw/scene3d: its saved arrays and picture): the
whole of a 3D field, translucent, on the demo supercell."""
import numpy as np
import pytest

from atmo3d.core import volume3d
from atmo3d.figures.draw import scene3d


@pytest.fixture(scope="module")
def rf(reg):
    return reg.get()


def _request(run, F, box, **vol):
    return dict(t=len(run.times) - 1, box=box, ztop=10.0, exag=2.0, smooth=0.75, res=0,
                isos=[], vecs=[], stream=dict(on=False, z=0.5, n=12, length=40.0, dir="forward",
                                              frame="storm", color_by="z", seed_box=None),
                ground=dict(on=False, var=None),
                vol=dict(volume3d.VOLUME, **vol), storm=(0.0, 0.0),
                fstorm=((0.0, 0.0), "ground-relative"))


def _box(run):
    return (float(run.xh[2]), float(run.xh[-3]), float(run.yh[2]), float(run.yh[-3]))


def test_axes_are_even_and_keep_to_the_budget():
    x, y, z = volume3d.volume_axes((0.0, 100.0, -20.0, 30.0), 15.0)
    assert x[0] == 0.0 and x[-1] == 100.0 and y[0] == -20.0 and z[-1] == 15.0
    assert np.allclose(np.diff(x), x[1] - x[0]) and np.allclose(np.diff(z), z[1] - z[0])
    assert 16 <= len(z) <= 48 and abs(z[1] - z[0] - 0.333) < 0.02
    assert 0.6 * volume3d.VOL_POINTS < len(x) * len(y) * len(z) < 1.4 * volume3d.VOL_POINTS
    assert abs((x[1] - x[0]) - (y[1] - y[0])) < 0.1 * (x[1] - x[0])  # (square columns)


def test_grid_volume_is_the_field_at_grid_points_and_empty_above_the_top(rf):
    run, F = rf
    t, name = len(run.times) - 1, F.role("refl")
    i0, i1, j0, j1, k = 3, 9, 4, 8, 5
    zs = [float(run.z[k]), float(run.z[-1]) + 1.0]
    a = volume3d.grid_volume(run, F, name, t, (run.xh[i0:i1], run.yh[j0:j1], zs))
    want = F.take(name, t, lambda v: np.asarray(v[k, j0:j1, i0:i1], np.float32))
    assert a.shape == (2, j1 - j0, i1 - i0)
    assert np.allclose(a[0], want, atol=1e-3, equal_nan=True)
    assert np.isnan(a[1]).all()


def test_layer_colours_reflectivity_on_its_scale_and_signed_fields_both_ways(rf):
    run, F = rf
    axes = volume3d.volume_axes(_box(run), 10.0)
    shape = tuple(len(v) for v in axes[::-1])
    refl = volume3d.volume_layer(F, dict(volume3d.VOLUME, var=F.role("refl")),
                                 np.full(shape, 20.0), axes)
    assert (refl["lo"], refl["hi"]) == (0.0, 75.0) and refl["cmap"] == "reflectivity"
    assert refl["opacity"][0] == [0.0, 0.0] and refl["opacity"][-1] == [1.0, 1.0]
    w = F.role("w")
    a = np.linspace(-3.0, 12.0, int(np.prod(shape))).reshape(shape)
    lay = volume3d.volume_layer(F, dict(volume3d.VOLUME, var=w, range="data"), a, axes)
    assert lay["lo"] == -lay["hi"] < 0  # (symmetric: clear at 0)
    assert lay["opacity"][0][1] == 1.0 and dict(map(tuple, lay["opacity"]))[0.5] == 0.0
    cus = volume3d.volume_layer(F, dict(volume3d.VOLUME, var=w, range="custom", lo=2.0,
                                        hi=20.0), a, axes)
    assert (cus["lo"], cus["hi"]) == (2.0, 20.0) and cus["opacity"][0][1] == 0.0


def test_build_scene_gives_the_volume_and_the_figure_draws_it(rf):
    run, F = rf
    box = _box(run)
    off = volume3d.build_scene(run, F, _request(run, F, box))
    assert off["volume"] is None
    sc = volume3d.build_scene(run, F, _request(run, F, box, on=True, var=F.role("refl")))
    v = sc["volume"]
    assert v["a"].shape == (len(v["z"]), len(v["y"]), len(v["x"]))
    assert np.isfinite(v["a"]).any() and np.nanmax(v["a"]) > 30.0
    fig = volume3d.scene_figure(sc["meshes"], sc["ground"], box, 10.0, 2.0, volume=v)
    surf = [d for d in fig.data if d.meta == "volume"]
    bar = [d for d in fig.data if d.meta == "volume bar"]
    assert surf and all(d.type == "mesh3d" for d in surf)
    assert len(bar) == 1 and bar[0].marker.cmin == 0.0 and bar[0].marker.cmax == 75.0
    assert [d.opacity for d in surf] == sorted(d.opacity for d in surf)  # (faintest first)


def test_volume_surfaces_lie_on_their_values_in_their_colours():
    vol = _ball_volume()
    ms = volume3d.volume_meshes(vol)
    assert ms and all(m["opacity"] >= volume3d.VOL_MIN_OPACITY for m in ms)
    f, o = np.asarray(vol["opacity"]).T
    for m in ms:
        q = m["value"] / 75.0
        assert abs(m["opacity"] - np.interp(q, f, o)) < 1e-9
        r = np.sqrt((m["x"] - 20) ** 2 + (m["y"] - 20) ** 2 + (2 * (m["z"] - 5)) ** 2)
        assert np.allclose(70.0 - 6.0 * r, m["value"], atol=1.0)  # (on the ball's shell)
        assert m["color"] == volume3d._colour_at(vol["colorscale"], q)
    # (a tight budget coarsens them)
    few = volume3d.volume_meshes(vol, max_faces=2000)
    assert sum(len(m["faces"]) for m in few) < sum(len(m["faces"]) for m in ms)


def test_a_request_without_a_volume_block_has_none(rf):
    run, F = rf
    req = _request(run, F, _box(run))
    req.pop("vol")
    assert volume3d.build_scene(run, F, req)["volume"] is None


def _ball_volume():
    x = y = np.linspace(0.0, 40.0, 41)
    z = np.linspace(0.0, 10.0, 21)
    Z, Y, X = np.meshgrid(z, y, x, indexing="ij")
    a = 70.0 - 6.0 * np.sqrt((X - 20) ** 2 + (Y - 20) ** 2 + (2 * (Z - 5)) ** 2)
    a[a < 0] = np.nan
    return dict(x=x, y=y, z=z, a=a.astype(np.float32), lo=0.0, hi=75.0,
                cmap="reflectivity", rev=False, op=1.0, opacity=volume3d.volume_opacity(False),
                colorscale=volume3d.floor_colorscale("reflectivity"),
                title="Reflectivity (dBZ)", name="Reflectivity (volume)")


def test_saved_arrays_round_trip_and_the_picture_shows_the_volume():
    vol = _ball_volume()
    d = scene3d.scene_data(dict(meshes=[], ground=None, vecs=[], stream=None, volume=vol),
                           (0.0, 40.0, 0.0, 40.0), 10.0)
    back = scene3d.scene_arrays(d)["volume"]
    assert np.allclose(back["a"], vol["a"], equal_nan=True) and back["cmap"] == "reflectivity"
    assert np.allclose(back["opacity"], vol["opacity"]) and back["op"] == 1.0
    pytest.importorskip("pyvista")
    sc = dict(box=(0.0, 40.0, 0.0, 40.0), ztop=10.0, exag=1.0, camera={},
              look=dict(outline=False))
    img, proj = scene3d.render(dict(volume=back), sc, (240, 180))
    (px, py), = scene3d.to_pixels(proj, [(20, 20, 5)], (240, 180))
    r, g, b = (int(c) for c in img[int(py), int(px), :3])
    assert (r, g, b) != (255, 255, 255)  # (the core is drawn over the white background)
    assert (img[2, 2, :3] == 255).all()  # (nothing in the corner)
    cmap, op = scene3d.volume_lut(back)
    assert op[0] == 0.0 and op[-1] == 1.0 and cmap.N == 256
