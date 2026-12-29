"""Characterization of the capability flags and gates per data type (CM1 demo run, synthetic
WoFS run): what each type offers, pinned."""
import os

import pytest

from atmo3d_cm1 import pdecomp
from atmo3d_cm1 import parcels
from atmo3d.registry import Registry
from synthetic_wofs import make_wofs


@pytest.fixture(scope="module")
def wofs_run(tmp_path_factory):
    root = make_wofs(str(tmp_path_factory.mktemp("exp") / "exp" / "20220523"))
    return Registry(os.path.dirname(root), 4, 2).get()[0]


def test_cm1_flags(reg):
    run = reg.get()[0]
    assert run.model == "cm1" and run.model_label == "CM1"
    assert run.terrain is False and run.traced_parcels is False
    assert run.storm_relative is True and run.geo is None


def test_wofs_flags(wofs_run):
    run = wofs_run
    assert run.model == "wofs" and run.model_label == "WoFS"
    assert run.terrain is True and run.traced_parcels is True
    assert run.storm_relative is False and run.geo is not None


def test_pressure_decomposition_is_cm1_only(wofs_run):
    assert pdecomp.can_compute(wofs_run) is False


def test_no_parcels_for_wofs(wofs_run):
    # (WoFS has no parcels, traced or otherwise)
    assert parcels.offered(wofs_run) is False and parcels.for_run(wofs_run) is None


def test_parcels_of_the_cm1_demo_come_from_files(reg):
    run = reg.get()[0]
    assert parcels.offered(run) == bool(parcels.find_files(run.path))


def test_members_only_for_wofs(reg, wofs_run):
    from atmo3d.core import models
    assert models.parts(reg.get()[0].path) == []
    assert len(models.parts(os.path.dirname(os.path.dirname(wofs_run.path)))) >= 1 \
        or models.root_of(wofs_run.path) != wofs_run.path


def test_model_registry_keys():
    from atmo3d.core import models
    assert {"cm1", "wofs"} <= set(models.MODELS)


# ---- capabilities (core.capabilities)

def test_capabilities_cm1(reg):
    from atmo3d.core import capabilities, track
    run = reg.get()[0]
    assert run.offers("soundings") and run.offers("pdecomp") and run.offers("tracking")
    assert not run.offers("terrain") and not run.offers("geo")
    assert not run.offers("native_polar")
    assert run.can("pdecomp") == pdecomp.can_compute(run)
    assert run.can("parcels") == parcels.offered(run)
    assert run.can("tracking") == track.available(run)
    assert run.can("storm_relative") and not run.can("traced_parcels")
    assert capabilities.of(run) == {n for n in capabilities.CAPS if run.can(n)}


def test_capabilities_wofs(wofs_run):
    run = wofs_run
    assert not run.offers("pdecomp") and not run.can("pdecomp")
    assert run.can("terrain") and run.can("geo")
    assert not run.offers("parcels") and not run.can("parcels")
    assert not run.can("storm_relative")
    assert run.offers("soundings") and run.offers("tracking")


def test_unknown_capability(reg):
    with pytest.raises(KeyError):
        reg.get()[0].can("no such thing")
