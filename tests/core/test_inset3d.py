"""The 3D workspace's locator map (viewer/geomap.py): on a run with a map projection only,
the 3D box outlined on it, its own toggle, kept by sessions."""

import json

import numpy as np
import pytest
from bokeh.document import Document

from atmo3d.core import geo
from atmo3d.viewer import geomap

WOFS = dict(MAP_PROJ=1, TRUELAT1=30.0, TRUELAT2=60.0, STAND_LON=-102.75,
            MOAD_CEN_LAT=33.75, CEN_LAT=33.75, CEN_LON=-102.75)


@pytest.fixture
def gv(reg, monkeypatch):
    """A Viewer on the demo supercell put on a Lambert grid (as a WoFS run is)."""
    from atmo3d.viewer import app as A
    run, F = reg.get()
    xh, yh = np.asarray(run.xh, np.float64), np.asarray(run.yh, np.float64)
    monkeypatch.setattr(run, "geo", geo.from_wrf(WOFS, xh, yh), raising=False)
    v = A.Viewer(run, F, reg=reg)
    page = v.main()
    v._page = page
    yield v
    v.close()


def _lonlat_of(v, x, y):
    """Back from the inset's x, y to lon, lat."""
    clon, k = v._inset3d_c
    return clon + np.asarray(x) / k, np.asarray(y)


def _dashed(v):
    """The 3D inset's outline is dashed (no box chosen yet)."""
    return len(v.inset3d_r.glyph.line_dash) > 0


def test_no_3d_inset_on_an_idealized_run(viewer):
    assert viewer.geo is None and viewer.inset3d is None
    viewer.workspace.value = "3D"
    assert len(viewer.v3_ws.objects) == 4  # (bar, scene, status, streamline card)
    assert "inset" not in viewer.session_state()["view3d"]
    viewer._set_box((10.0, 30.0, 10.0, 30.0))  # (nothing to outline: no error)


def test_3d_inset_on_a_geo_run_follows_the_box(gv):
    v = gv
    assert v.inset3d is not None and v.inset is not None
    assert v.inset3d.styles["right"] == "12px" and v.inset3d.styles["pointer-events"] == "none"
    assert v.inset3d.styles["position"] == "absolute"
    # before a box: the view (here the whole domain), dashed
    x0, x1, y0, y1 = v.extent
    lon, lat = whole = _lonlat_of(v, v.inset3d_src.data["x"], v.inset3d_src.data["y"])
    lo, hi, la, lb = v.geo.box((x0, x1), (y0, y1))
    assert np.isclose(lon.min(), lo, atol=1e-6) and np.isclose(lat.max(), lb, atol=1e-6)
    assert _dashed(v)
    # the 3D workspace gets it when first opened; the Scene drawer has its checkbox
    v.workspace.value = "3D"
    assert any(o is v.inset3d for o in v.v3_ws.objects)
    assert v.v3_inset in v.v3_drawer.items["scene"][1].objects
    # a box: its outline, solid
    v._set_box((x0 + 5.0, x0 + 15.0, y0 + 5.0, y0 + 10.0))
    lon, lat = _lonlat_of(v, v.inset3d_src.data["x"], v.inset3d_src.data["y"])
    lo, hi, la, lb = v.geo.box((x0 + 5.0, x0 + 15.0), (y0 + 5.0, y0 + 10.0))
    assert np.isclose(lon.min(), lo, atol=1e-6) and np.isclose(lon.max(), hi, atol=1e-6)
    assert np.isclose(lat.min(), la, atol=1e-6) and np.isclose(lat.max(), lb, atol=1e-6)
    assert lon.max() < whole[0].max()
    assert not _dashed(v)
    # "Use map view" after zooming the map
    v.view = (x0 + 1.0, x0 + 3.0, y0 + 1.0, y0 + 2.0)
    v._on_use_view(None)
    assert v.box == v.view
    lon, _ = _lonlat_of(v, v.inset3d_src.data["x"], v.inset3d_src.data["y"])
    assert np.isclose(lon.min(), v.geo.box((x0 + 1.0, x0 + 3.0), (y0 + 1.0, y0 + 2.0))[0],
                      atol=1e-6)
    # removed: back to the view, dashed
    v._remove_box()
    assert _dashed(v)
    v._page.get_root(Document())  # (the page's models build, the inset's too)


def test_3d_inset_toggle_leaves_the_map_inset_alone(gv):
    v = gv
    v.v3_inset.value = False
    assert not v.inset3d.visible and v.inset.visible
    v.geo_inset.value = False
    assert not v.inset.visible and not v.inset3d.visible
    v.v3_inset.value = True
    assert v.inset3d.visible and not v.inset.visible


def test_3d_inset_kept_by_a_session(gv):
    v = gv
    v._set_box((v.extent[0] + 2.0, v.extent[0] + 12.0, v.extent[2] + 2.0, v.extent[2] + 9.0))
    v.v3_inset.value = False
    s = json.loads(json.dumps(v.session_state()))
    assert s["view3d"]["inset"] is False
    v.v3_inset.value = True
    v._remove_box()
    assert v.apply_session(s) == []
    assert v.v3_inset.value is False and not v.inset3d.visible
    assert not _dashed(v)
    lon, _ = _lonlat_of(v, v.inset3d_src.data["x"], v.inset3d_src.data["y"])
    assert np.isclose(lon.min(), v.geo.box(v.box[:2], v.box[2:])[0], atol=1e-6)


def test_inset_outline_is_the_box_in_lon_lat():
    xh = yh = np.linspace(-50.0, 50.0, 101)
    g = geo.from_wrf(WOFS, xh, yh)
    ins, c = geomap.inset_figure(g, (-50.0, 50.0, -50.0, 50.0))
    x, y = geomap.inset_outline(g, (-10.0, 10.0, -5.0, 5.0), c)
    assert len(x) == 68 and np.isfinite(x).all()
    lon, lat = g.lonlat(np.array([-10.0, 10.0]), np.array([-5.0, 5.0]))
    assert np.isclose(c[0] + x[0] / c[1], lon[0]) and np.isclose(y[0], lat[0])
