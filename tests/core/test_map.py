"""The difference of two runs on different grids (core.render.minus_plane)."""

import numpy as np

from atmo3d.core import render


def test_difference_on_another_grid_is_interpolated():
    """minus_plane: another run on a different grid is interpolated onto this one
    (blank outside its domain)."""
    from types import SimpleNamespace as NS

    class Flds:
        def __init__(self, x, y):
            self.run = NS(xh=x, yh=y, name="r")
            X, Y = np.meshgrid(x, y)
            self.a = (2 * X + Y).astype(np.float32)

        def __contains__(self, n):
            return True

        def plane(self, *a, **k):
            return self.a

    A = Flds(np.arange(0.0, 10.0, 1.0), np.arange(0.0, 8.0, 1.0))
    B = Flds(np.arange(0.0, 6.0, 0.5), np.arange(0.0, 6.0, 0.5))  # (finer, smaller)
    b = render.minus_plane(A, B, "f", 0, "height", 1.0)
    assert b.shape == A.a.shape
    inside = np.isfinite(b)
    assert inside[:6, :6].all() and not inside[:, 6:].any() and not inside[6:, :].any()
    np.testing.assert_allclose(b[inside], A.a[inside], atol=1e-5)  # (a linear field)
    assert render.minus_plane(A, A, "f", 0, "height", 1.0) is A.a
