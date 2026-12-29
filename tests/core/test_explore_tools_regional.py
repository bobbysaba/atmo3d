"""Explore profiles use the same horizontal mask at every native level."""
from types import SimpleNamespace

import numpy as np
import pytest

from atmo3d.api.probability import events, trailing
from atmo3d.api import levels
from atmo3d.api.regional import Series
from atmo3d.core.run import MissingAtTime
from grid_ns import GridNS


def test_conditional_profile():
    class Fields:
        run = SimpleNamespace(grid=True, nk=2)

        def plane(self, name, t, mode, k):
            if name == "mask":
                return np.array([[0., 1., np.nan]])
            return np.array([[9., k + 2., 10.]])

    query = Series(source="a", field="w", level=0, start=0, time_height=True,
                   statistic="max", threshold=0,
                   conditions=[dict(field="mask", level=0, op="gt", value=0)])
    assert query.profile(Fields(), 0, np.s_[:, :], 2) == [2., 3.]


def test_member_votes_once_and_missing_is_not_a_miss():
    assert list(trailing([0, 15, 75], 2, 1)) == [1, 2]
    plane = np.array([[2., 3., np.nan]])
    hit, valid = events([plane, plane], 2., True)
    assert hit.tolist() == [[False, True, False]]
    assert valid.tolist() == [[True, True, False]]
    hit, valid = events([plane], 2., True, region=np.s_[:, :2])
    assert hit.tolist() == valid.tolist() == [[True, True, False]]


def test_region_follows_the_storm_between_fixes_and_reduces_a_percentile():
    axis = np.arange(11.)
    run = GridNS(grid=True, nk=1, dx=1000., dy=1000., ni=11, nj=11, xh=axis, yh=axis)
    fields = SimpleNamespace(run=run, plane=lambda *_: np.broadcast_to(axis, (11, 11)))
    query = Series(source="a", field="w", level="1.5km", start=0, statistic="percentile", threshold=100,
                   follow=dict(radius=1.5, fixes={0: dict(x=2, y=5), 2: dict(x=6, y=5)}))
    # Centred on x = 2, then halfway to the next fix; the disc reaches one cell either side.
    assert [query.reduce(query.sample(fields, t, np.s_[:, :])) for t in (0, 1)] == [3., 5.]
    with pytest.raises(MissingAtTime):
        query.sample(fields, 3, np.s_[:, :])


def test_levels_are_numbers_heights_or_column_extremes():
    grid, radar = SimpleNamespace(grid=True, nk=4), SimpleNamespace(grid=False, nk=4)
    assert [levels.split(grid, levels.read(k)) for k in ("9", "1.5km", "2msl", "max")] == [
        ("level", 3), ("height", 1.5), ("msl", 2.), ("colmax", 0)]
    assert levels.split(radar, 2) == ("sweep", 2)
    for bad in ("x", "km", "1e3km", "-1km", ""):
        with pytest.raises(ValueError):
            levels.read(bad)
    with pytest.raises(ValueError):
        levels.split(radar, "2msl")
