"""Display geometry in scene kilometres. Never modify cached trajectories."""
import numpy as np

from . import parcels as P


def inside(x, y, z, box, top):
    a, b, c, d = box
    return ((min(a, b) <= x) & (x <= max(a, b)) &
            (min(c, d) <= y) & (y <= max(c, d)) & (0 <= z) & (z <= top))


def paths(tr, idx, box, top, per, variable, fade, ids=None):
    """Clip before subsampling so skipped gaps cannot turn into chords."""
    if len(idx) < 2:
        return [], 0
    sl = slice(idx[0], idx[-1] + 1)
    x, y, z = (tr[k][sl] for k in "xyz")
    valid = inside(x, y, z, box, top)
    if variable:
        valid &= np.isfinite(tr[variable][sl])
    joined = P.joined(x, y, per) & valid[:-1] & valid[1:]
    offsets = idx - idx[0]
    if len(idx) != len(x):
        joined = np.logical_and.reduceat(joined, offsets[:-1], axis=0)
    # Only emit vertices belonging to at least one visible segment.
    n = min(3, len(joined)) if fade else 1
    edges = np.linspace(0, len(joined), n + 1, dtype=int)
    bands = []
    for a, b in zip(edges, edges[1:]):
        links = joined[a:b]
        keep = links.any(axis=0)
        if not keep.any():
            bands.append(None)
            continue
        links = links[:, keep]
        used = np.zeros((b - a + 1, keep.sum()), bool)
        used[:-1] |= links
        used[1:] |= links
        ix = np.ix_(idx[a:b + 1], keep)
        cols = {k: np.where(used, tr[k][ix], np.nan) for k in "xyz"}
        if variable:
            cols["c"] = np.where(used, tr[variable][ix], 0.)
        if ids is not None:
            cols["pid"] = np.broadcast_to(ids[keep], used.shape)
            cols["sample"] = np.broadcast_to(idx[a:b + 1, None], used.shape)
        bands.append(P.polylines(cols, breaks=~links & used[:-1] & used[1:]))
    return bands, int(joined.any(axis=0).sum())


def mesh(path, width, arrows):
    """Six-sided segment sleeves or arrowheads pointing toward the later sample."""
    xyz = np.column_stack([path[k] for k in "xyz"])
    delta = np.diff(xyz, axis=0)
    length = np.linalg.norm(delta, axis=1)
    i = np.flatnonzero(length > 1e-7)
    if not len(i):
        return {}
    axis = delta[i] / length[i, None]
    ref = np.eye(3)[np.argmin(abs(axis), axis=1)]
    u = np.cross(axis, ref)
    u /= np.linalg.norm(u, axis=1)[:, None]
    v = np.cross(axis, u)
    angle = np.arange(6)[:, None] * np.pi / 3
    ring = (u[:, None] * np.cos(angle) + v[:, None] * np.sin(angle))
    end = xyz[i + 1]
    if arrows:
        size = np.minimum(length[i, None] * .6, .18 * width)
        base = end - size * axis
        vertices = np.concatenate([base[:, None] + ring * size[:, None] * .4,
                                   end[:, None]], axis=1)
    else:
        ring *= .035 * width
        vertices = np.concatenate([xyz[i, None] + ring, end[:, None] + ring], axis=1)
    start = np.arange(len(i))[:, None] * vertices.shape[1]
    a = start + np.arange(6)
    b = start + np.roll(np.arange(6), -1)
    if arrows:
        faces = (a, b, np.broadcast_to(start + 6, a.shape))
    else:
        faces = (np.c_[a, b], np.c_[b, b + 6], np.c_[a + 6, a + 6])
    x, y, z = vertices.reshape(-1, 3).T
    data = dict(x=x, y=y, z=z, **{k: f.ravel() for k, f in zip("ijk", faces)})
    for key in ("pid", "sample"):
        if key in path:
            values = path[key]
            data[key] = (np.repeat(values[i + 1], 7) if arrows else
                         np.repeat(np.column_stack([values[i], values[i + 1]]), 6))
    if "c" in path:
        colors = path["c"]
        if arrows:
            data["intensity"] = np.repeat(colors[i + 1], 7)
        else:
            data["intensity"] = np.repeat(np.column_stack([colors[i], colors[i + 1]]), 6)
    return data


def volume(shape, center, size, radius, shift):
    """Physical rule and display wireframe. Plotly exaggerates aspect only."""
    x, y, z = center
    dx, dy = shift
    a, b, h = (v / 2 for v in size)
    if not np.isfinite([*center, *size, radius, dx, dy]).all():
        raise ValueError("Enter finite coordinates and dimensions.")
    if (shape == "Box" and min(a, b) <= 0) or (shape != "Sphere" and h <= 0):
        raise ValueError("Enter positive dimensions.")
    if shape != "Box" and radius <= 0:
        raise ValueError("Enter a positive radius.")
    rule = {}
    paths = []
    if shape != "Sphere":
        rule["z"] = [z - h, z + h]
    if shape == "Box":
        rule["box"] = [x + dx - a, x + dx + a, y + dy - b, y + dy + b]
        u = np.array([-a, a, a, -a, -a])
        v = np.array([-b, -b, b, b, -b])
    else:
        rule["near"] = [x + dx, y + dy, *([z] if shape == "Sphere" else []), radius]
        theta = np.linspace(0, 2 * np.pi, 65)
        u, v = radius * np.cos(theta), radius * np.sin(theta)
    if shape == "Sphere":
        for angle in np.arange(4) * np.pi / 4:
            paths.append((u * np.cos(angle), u * np.sin(angle), v))
        paths.append((u, v, np.zeros_like(u)))
    else:
        for level in (-h, h):
            paths.append((u, v, np.full_like(u, level)))
        for i in range(0, len(u) - 1, (len(u) - 1) // 4):
            paths.append(([u[i]] * 2, [v[i]] * 2, [-h, h]))
    xyz = np.concatenate([np.pad(np.asarray(path, float), ((0, 0), (0, 1)),
                                 constant_values=np.nan) for path in paths], axis=1)
    return rule, xyz + np.asarray(center)[:, None]
