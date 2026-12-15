"""The time scrubber's frames, without widgets: the output times a figure can be previewed at,
using the same time references and output steps as animation."""

import json
from collections.abc import Sequence

import numpy as np

from .. import spec as fg


def scrub_key(doc):
    """What the frames depend on: where the panels are in time and the output times of runs
    paired by output number.  None if nothing steps."""
    if not fg.animated(doc):
        return None
    refs = fg.time_refs(doc)
    if not refs:
        return None
    return json.dumps([refs, fg.doc_window_ends(doc),
                       [r.get("outputs_s") for r in doc.get("runs") or []]], default=float)


class _Frames(Sequence):
    """Only materialise the selected offset or label, even for long runs."""

    def __init__(self, indices, get):
        self.indices, self.get = indices, get

    def __len__(self):
        return len(self.indices)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return _Frames(self.indices[i], self.get)
        return self.get(int(self.indices[i]))


def scrub_frames(doc, open_run):
    """Index valid outputs across gaps, retaining the saved output as the origin."""
    refs = fg.time_refs(doc)
    empty = [], [], 0
    if not refs:
        return empty
    runs = {p: open_run(p) for p, _ in refs}
    run = runs[refs[0][0]]
    times = np.asarray(run.times, dtype=float)
    if not times.size:
        return empty
    origin = fg.tindex(run, refs[0][1])
    if origin is None:
        return empty
    outputs = {r["path"]: np.asarray(r["outputs_s"], dtype=float)
               for r in doc.get("runs") or [] if r.get("outputs_s")}
    delta = times - times[origin]
    steps = np.arange(len(times)) - origin
    valid = np.ones(len(times), dtype=bool)

    def shifted(path, t):
        if path not in outputs:
            return t + delta
        axis = outputs[path]
        start = np.argmin(abs(axis - t))
        if abs(axis[start] - t) > 1:
            # Window ends may fall between outputs.
            from ..draw import output_number
            indices = output_number(axis, t) + steps
            return np.interp(indices, np.arange(len(axis)), axis, left=np.nan, right=np.nan)
        indices = start + steps
        return np.where((indices >= 0) & (indices < len(axis)),
                        axis[indices.clip(0, len(axis) - 1)], np.nan)

    for path, t in set(refs):
        axis = np.asarray(runs[path].times, dtype=float)
        if not axis.size:
            return empty
        target = shifted(path, t)
        valid &= np.searchsorted(axis, target - 1) < np.searchsorted(axis, target + 1, side="right")
    for path, t in fg.doc_window_ends(doc):
        valid &= shifted(path, t) <= runs[path].times[-1] + 1
    indices = np.flatnonzero(valid)
    if len(indices) < 2 or not valid[origin]:
        return empty

    def offset(i):
        dt = float(times[i] - times[origin])
        return fg.OutputStep(dt, i - origin) if outputs else dt

    return _Frames(indices, offset), _Frames(indices, run.time_label), int(indices.searchsorted(origin))
