"""One vote per member, regardless of the number of qualifying samples."""
import numpy as np


def trailing(times, end, minutes):
    start = times[end] - 60 * minutes
    return range(int(np.searchsorted(times, start)), end + 1)


def events(planes, threshold, above, spacing=None, radius=0., region=None):
    """Return hit and coverage masks for one member on the native grid."""
    hit = valid = None
    for plane in planes:
        finite = np.isfinite(plane)
        exceeds = finite & ((plane > threshold) if above else (plane < threshold))
        if hit is None:
            hit, valid = exceeds, finite
        else:
            hit |= exceeds
            valid |= finite
    if region is not None:
        for mask in (hit, valid):
            inside = mask[region].any()
            mask[:] = False
            mask[region] = inside
    elif radius:
        from scipy.ndimage import distance_transform_edt

        for mask in (hit, valid):
            if mask.any():
                mask[:] = distance_transform_edt(~mask, sampling=spacing) <= radius
    return hit, valid
