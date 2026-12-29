"""Checks on your own CM1 output: the run opens, and a map, a sounding, a cross-section
and a series work on it.  Reads only (never writes into the run).

  ATMO3D_TEST_RUN=/path/to/run pytest -m real

Use a run whose files are not too large: every 3D field read here is read whole."""
import os

import numpy as np
import pytest

RUN = os.environ.get("ATMO3D_TEST_RUN")
pytestmark = [pytest.mark.real,
              pytest.mark.skipif(not RUN, reason="set ATMO3D_TEST_RUN to a CM1 run folder")]


@pytest.fixture(scope="module")
def real():
    """(run, Fields, the output halfway through)"""
    from atmo3d.registry import Registry
    run, F = Registry(os.path.abspath(os.path.expanduser(RUN)), 8, None).get()
    return run, F, len(run.times) // 2


def test_opens(real):
    run = real[0]
    assert len(run.files) >= 1 and run.ni > 1 and run.nj > 1 and run.nk > 1
    assert len(run.times) == len(run.files)


def test_map(real):
    run, F, t = real
    a = F.plane("dbz" if "dbz" in F else "winterp", t, "height", 1.0)
    assert a.shape == (len(run.yh), len(run.xh)) and np.isfinite(a).any()


def test_sounding(real):
    from atmo3d.figures.spec import panels
    run, _, t = real
    x0, x1, y0, y1 = run.extent
    where = dict(kind="pt", x=(x0 + x1) / 2, y=(y0 + y1) / 2, avg=0.0)
    prof = panels.sounding_column(run, dict(time_s=float(run.times[t]), where=where), {})["prof"]
    assert np.all(np.isfinite(prof["T"])) and np.all(np.diff(prof["p"]) < 0)


def test_cross_section(real):
    from atmo3d.core import render
    run, F, t = real
    x0, x1, y0, y1 = run.extent
    y = (y0 + y1) / 2
    s, fi, fj, _ = render.section_coords(run, (x0 + 0.25 * (x1 - x0), y), (x0 + 0.75 * (x1 - x0), y))
    a = render.section_field(F, "winterp", t, fi, fj, np.linspace(0.5, 10.0, 20))
    assert a.shape == (20, s.size) and np.isfinite(a).any()


def test_series(real, tmp_path, monkeypatch):
    from atmo3d.core import series as S
    monkeypatch.setattr(S, "CACHE_DIR", str(tmp_path))
    run, F, _ = real
    r = S.normalize(dict(field="winterp", vmode="height", z=1.0, z0=0.0, z1=0.0,
                         region="domain", reduce="max"))
    ds, skipped = S.compute(run, F, r, S.empty(run, r))
    assert not skipped and int(ds.computed.sum()) == len(run.times)
