"""A map fill's own mask (C8): show the fill only where another field passes a threshold,
e.g. w only where reflectivity >= 30 dBZ at 1 km. Each overlay is its own /api/map request,
so each carries an independent mask.

Masked cells become missing, exactly as the reader's own missing values do (NaN: not
drawn, not hovered). The fill's colour range is worked out before masking, so turning a
mask on or off never changes the colours. Cells where the mask field itself is missing are
hidden: an unknown condition is not a pass."""

import operator
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from . import levels

OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}


class FillMask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    k: levels.Level = 0  # the mask field's own level (or sweep), independent of the fill's
    op: Literal[">", ">=", "<", "<="]
    value: float

    def check(self, run, F):
        if self.field not in F:
            raise ValueError(f"unknown mask field {self.field!r}")
        if not np.isfinite(self.value):
            raise ValueError("the mask threshold must be finite")
        if isinstance(self.k, str):
            levels.split(run, self.k)
            return
        if run.grid and F[self.field].ndim == 3 and self.k >= run.nk:
            raise ValueError(f"mask level {self.k} is above the top level")
        if not run.grid and self.k >= run.nsweeps:
            raise ValueError(f"mask sweep {self.k} is not in this volume ({run.nsweeps} sweeps)")

    def head(self, run, F):
        d = F[self.field]
        mode, value = levels.split(run, self.k)
        z = None if not run.grid or d.ndim != 3 else float(run.z[value]) if mode == "level" \
            else value if mode in ("height", "msl") else None
        return dict(field=self.field, label=d.label, units=d.units, k=self.k, z=z,
                    op=self.op, value=self.value)

    def apply(self, run, F, t, values, window, motion=None):
        """values (the fill on the map window) with failing cells set to NaN (a copy).
        window: (j0, j1, i0, i1, stride) on a grid, or the reader's map window on sweeps."""
        if run.grid:
            j0, j1, i0, i1, s = window
            m = F.plane(self.field, t, *levels.split(run, self.k))[j0:j1:s, i0:i1:s]  # (2D fields ignore k)
        else:
            m = run.map_plane(F, self.field, t, *levels.split(run, self.k), window,
                              F.tracked(self.field, motion))[2]
        if m.shape != values.shape:
            raise ValueError("the mask field is not on the fill's grid")
        with np.errstate(invalid="ignore"):
            keep = OPS[self.op](m, self.value) & np.isfinite(m)
        return np.where(keep, values, np.nan).astype(values.dtype, copy=False)

    def passes(self, F, t, motion=None):
        """Whether each sample of the mask field's volume passes: its native shape (the
        surfaces of a run with no grid, core.volume3d.build_scene's "keep")."""
        m = F.volume(self.field, t, F.tracked(self.field, motion))
        with np.errstate(invalid="ignore"):
            return OPS[self.op](m, self.value) & np.isfinite(m)

    def volume_part(self, run, F, t, volume, box, iso, heights=None, stride=1, part=False):
        """(volume, heights) inside the scene box for volume3d.isosurface(part=True), the
        points failing the mask moved outside the iso surface: below it for iso >= 0 (a
        surface around larger values: dBZ, updrafts), above it for a negative iso
        (downdrafts, cold pools).  A 2D mask field holds for its whole column; k is unused.
        part: volume and heights are already the box at the stride (volume3d.isosurface)."""
        from ..core.volume3d import box_indices
        i0, i1, j0, j1 = box_indices(run, box)
        cut = np.s_[:, j0:j1:stride, i0:i1:stride]
        if F[self.field].ndim != 3:
            m = F.plane(self.field, t, "level", 0)[None][cut]
        elif part:
            m = F.strided(self.field, t, 0, len(volume), j0, j1, i0, i1, stride)
        else:
            m = F.volume(self.field, t)[cut]
        with np.errstate(invalid="ignore"):
            keep = OPS[self.op](m, self.value) & np.isfinite(m)
        out = np.array(volume if part else volume[cut], np.float32)
        out[~np.broadcast_to(keep, out.shape)] = iso - 1.0 if iso >= 0 else iso + 1.0
        return out, heights if part or heights is None else heights[cut]

