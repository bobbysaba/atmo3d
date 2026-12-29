"""Log colour scales (core/logscale.py): their ranges, the service's fills and sections, and the
same colours in Figures."""
import json

import numpy as np
import pytest

from api_demo import client, unpack  # noqa: F401
from atmo3d.core import logscale as L


def test_automatic_range_is_whole_decades():
    assert L.auto_range(np.array([[np.nan, 0.0, 0.004], [0.2, 37.0, np.nan]])) == (1e-3, 100.0, 0.0)
    assert L.auto_range(np.array([1.0, 10.0])) == (1.0, 10.0, 0.0)
    assert L.auto_range(np.array([1e-20] * 50 + [5.0]))[:2] == (10.0 ** (1 - L.DECADES), 10.0)
    assert L.auto_range(np.array([0.0, np.nan])) == (0.1, 1.0, 0.0)
    assert L.auto_range(np.array([-17.0, 0.02, 37.0])) == (-100.0, 100.0, 0.1)
    assert L.auto_range(np.array([-1e-12, 0.3, 2.0]))[2] == 0  # (a mixing ratio's negative noise)


def test_a_typed_range():
    assert L.set_range(0.0, 50.0) == (0.05, 50.0, 0.0) and L.set_range(2.0, 50.0) == (2.0, 50.0, 0.0)
    assert L.set_range(-30.0, 30.0) == (-30.0, 30.0, 0.1) and L.set_range(-50.0, -10.0)[2] == 0.1


def test_symlog_and_back():
    v = np.array([-100.0, -5.0, -0.1, -0.05, 0.0, 0.05, 1.0, 100.0])
    np.testing.assert_allclose(L.symlog(v, 0.1), [-4, -1 - np.log10(50), -1, -0.5, 0, 0.5, 2, 4])
    np.testing.assert_allclose(L.unsymlog(L.symlog(v, 0.1), 0.1), v)


def test_figures_place_values_as_explore_does():
    from matplotlib.colors import LogNorm

    from atmo3d.figures.draw.base import _norm, _steps, colormap
    lay = dict(scale="log", vmin=-10.0, vmax=100.0, cmap="RdBu_r")
    lo, hi = L.palette_ends(-10.0, 100.0, 0.1)
    v = np.array([-10.0, -1.0, -0.02, 0.0, 0.05, 0.3, 40.0, 100.0])
    np.testing.assert_allclose(_norm(lay, None)(v), (L.symlog(v, 0.1) - lo) / (hi - lo), atol=1e-12)
    assert _steps(lay, 4)[[0, -1]].tolist() == pytest.approx([-10.0, 100.0])
    white = colormap("RdBu_r", lo=lo, hi=hi)(float(_norm(lay, None)(0.0)))
    assert min(white[:3]) > 0.95  # (a diverging map stays white at 0)
    assert isinstance(_norm(dict(lay, vmin=0.0), None), LogNorm)


@pytest.mark.parametrize("name", ["qv", "winterp"])
def test_the_service_draws_a_log_fill(client, name):  # noqa: F811
    q = dict(t=6, fill=name, fk=5, contour="", levels="", log="true")
    head, a = unpack(client.get("/api/map", params=q).content)
    fill = head["layers"][0]
    signed = name == "winterp"
    assert (fill["log"] > 0) == signed and len(fill["palette"]) == 256
    assert fill["lo"] == -fill["hi"] if signed else fill["lo"] > 0
    linear = unpack(client.get("/api/map", params=dict(q, log="false")).content)
    assert "log" not in linear[0]["layers"][0]
    np.testing.assert_array_equal(a["fill:values"], linear[1]["fill:values"])  # (values as they are)
    typed = unpack(client.get("/api/map", params=dict(q, low=0, high=50)).content)[0]["layers"][0]
    assert (typed["lo"], typed["hi"], typed["log"]) == (0.05, 50.0, 0)


def test_the_service_draws_a_log_section(client):  # noqa: F811
    style = dict(log=True, fills=[dict(field="qv", log=True)])
    q = dict(t=6, line="-20,-20,20,20", section="winterp", section_style=json.dumps(style))
    r = client.get("/api/map", params=q)
    assert r.status_code == 200, r.text
    s = unpack(r.content)[0]["section"]
    assert s["log"] > 0 and s["lo"] == -s["hi"] and s["fills"][0]["log"] == 0
