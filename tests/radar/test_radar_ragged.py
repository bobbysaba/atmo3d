"""CfRadial files whose rays have different numbers of gates (n_gates_vary: fields 1D
on n_points, as the ATD MPAR files), on synthetic volumes (synthetic_radar.write_ragged)."""
import numpy as np
import pytest

import synthetic_radar as S
from atmo3d.core import models

atmo3d_radar = pytest.importorskip("atmo3d_radar")
from atmo3d_radar import cfradial  # noqa: E402


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    d = tmp_path_factory.mktemp("ragged")
    S.write_ragged(str(d))
    return str(d)


@pytest.fixture(scope="module")
def run(folder):
    return models.open_run(folder, workers=1, cache_gb=0.5)


def _want(sw, k, fn, quantized=False):
    """(nr, NG) of fn on sweep k's rays (by azimuth): NaN past each ray's gates."""
    out = np.full((sw.nr, S.NG), np.nan, np.float32)
    first = S.RAGGED_FIRST[k]
    for j, i in enumerate(sw.order[k]):
        a = sw.az[k][j]
        g = first + np.arange(S.rgates(k, i))
        val = fn(a, g, S.RAGGED_FIXED[k])
        if quantized:
            val = np.round(val * 2) / 2
            val[g % 7 == 0] = np.nan
        out[j, g] = val
    return out


def test_detected_as_radar_and_ragged(folder, run):
    assert models.detect(folder).key == "radar"
    assert models.summary(folder) == "2 volumes"
    assert run.format == "cfradial"
    assert run.sweeps(0).ragged is not None
    assert run.time_label(0) == "23:26:58 UTC"


def test_the_short_names_are_listed_and_play_their_roles(run):
    assert {"REF", "VEL", "velocity_dealiased"} <= set(run.vars)
    assert run.role("refl") == "REF"
    assert run.velocity == "VEL"
    assert run.catalog.natives["REF"][0] == "Reflectivity"


def test_volume_puts_each_ray_on_its_gates(run):
    sw = run.sweeps(0)
    vol = run.volume("REF", 0)
    assert vol.shape == (2, S.NRAY, S.NG) and vol.dtype == np.float32
    for k in range(2):
        assert np.allclose(vol[k], _want(sw, k, S.refl, quantized=True), atol=1e-4,
                           equal_nan=True)
    v = run.volume("VEL", 1)
    sw1 = run.sweeps(1)
    for k in range(2):
        assert np.allclose(v[k], _want(sw1, k, S.vel), atol=1e-4, equal_nan=True)


def test_ray_start_range_shifts_the_gates(run):
    v = run.read_sweep("VEL", 0, 1)  # (sweep 1 starts one gate out)
    assert np.isnan(v[:, 0]).all() and np.isfinite(v[:, 1]).all()


def test_read_sweep_matches_the_volume(run):
    vol = run.volume("VEL", 0)
    for k in range(2):
        assert np.allclose(run.read_sweep("VEL", 0, k), vol[k], equal_nan=True)


def test_dealiasing_uses_the_short_velocity_name(run):
    d = run.read_sweep("velocity_dealiased", 0, 0)
    v = run.read_sweep("VEL", 0, 0)
    # (no folds in the analytic field: nothing changes)
    assert np.allclose(d, v, atol=1e-3, equal_nan=True)


def test_gate_dims():
    import netCDF4
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        p = S.write_ragged(t)[0]
        with netCDF4.Dataset(p) as d:
            assert cfradial.is_ragged(d) and cfradial.gate_dims(d) == ("n_points",)


def test_the_contract_check_passes(folder):
    from atmo3d.testing import check_datatype
    check_datatype("radar", folder)
