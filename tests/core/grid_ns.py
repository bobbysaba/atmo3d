"""A stand-in run's grid for tests: a namespace with xh, yh and what GridPositions gives."""
from types import SimpleNamespace

from atmo3d.core.run import GridPositions


class GridNS(GridPositions, SimpleNamespace):
    pass
