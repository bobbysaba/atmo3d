"""Reference fields on native faces and scalar centers, coordinates in km."""
import numpy as np
import pytest

from atmo3d.core.fields import hgrad
from atmo3d.core.run import _destagger


@pytest.mark.parametrize("faces", [
    ([0, 1, 2, 3], [0, 1, 2, 3], [0, 1, 2, 3]),
    ([0, 1, 3, 7], [0, 2, 3, 6], [0, .2, .6, 2]),
], ids=["uniform", "stretched"])
def test_face_samples_and_missing_neighbors(faces):
    centers = [(np.array(f[1:]) + f[:-1]) / 2 for f in faces]
    x, y, z = centers

    def field(x, y, z):
        return 2 * np.asarray(x) + 3 * np.asarray(y)[:, None] + np.asarray(z)[:, None, None]

    expected = field(x, y, z)
    for i, axis in enumerate("xyz"):
        coords = centers.copy()
        coords[i] = faces[i]
        samples = field(*coords)
        actual = _destagger(samples, axis)
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12)
        for op, slope in (("ddx", .002), ("ddy", .003)):
            np.testing.assert_allclose(hgrad(op, actual, x, y), slope, rtol=0, atol=1e-12)

        samples[1, 1, 1] = np.nan
        masked = expected.copy()
        index = [1, 1, 1]
        index[2 - i] = slice(0, 2)
        masked[tuple(index)] = np.nan
        np.testing.assert_allclose(_destagger(samples, axis), masked, rtol=0, atol=1e-12,
                                   equal_nan=True)
