"""Regional statistics on the same native planes shown in Explore."""
import operator
from functools import cached_property
from typing import Literal

import numpy as np
from matplotlib.ticker import MaxNLocator
from pydantic import BaseModel, Field, FiniteFloat

from ..core import dist, series
from ..core.run import MissingAtTime, check_cancelled
from ..figures import draw
from . import levels

KEPT = 24  # series a run's snapshot keeps in memory


class Plane(BaseModel):
    field: str
    level: levels.Level

    def plane(self, fields, t):
        return fields.plane(self.field, t, *levels.split(fields.run, self.level))

    def read_bytes_of(self, fields):
        return fields.read_bytes(self.field, levels.split(fields.run, self.level)[0])

    def validate_plane(self, info):
        field = next((f for f in info["fields"] if f["name"] == self.field), None)
        if not info["capabilities"].get("grid") or not field:
            raise ValueError("Select a gridded map field")
        if isinstance(self.level, int) and self.level >= (info["nk"] if field["ndim"] == 3 else 1):
            raise ValueError("Invalid model level")


class Condition(Plane):
    op: Literal["lt", "le", "gt", "ge"]
    value: FiniteFloat


class Fix(BaseModel):
    x: FiniteFloat
    y: FiniteFloat


class Follow(BaseModel):
    """A disc about a tracked storm: its centre at each output is the fix there, or between
    the fixes either side (core.series.track_centers); none before the first or after the last."""
    radius: FiniteFloat = Field(gt=0)
    fixes: dict[int, Fix] = Field(min_length=1, max_length=20000)

    @cached_property
    def centers(self):
        return series.track_centers({t: fix.model_dump() for t, fix in self.fixes.items()}, 0)


class Region(Plane):
    source: str
    follow: Follow | None = None  # (instead of a box)
    conditions: list[Condition] = Field(default_factory=list, max_length=8)
    box: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat] | None = None

    def region(self, info):
        self.validate_plane(info)
        for condition in self.conditions:
            condition.validate_plane(info)
        if self.follow and (self.box or "xh" not in info):
            raise ValueError("A region around the storm takes no box and needs a horizontal grid")
        if self.box is None:
            return np.s_[:, :]

        def span(axis, low, high):
            if not axis[0] <= low < high <= axis[-1]:
                raise ValueError("Select a region inside the domain")
            i = np.searchsorted(axis, low)
            j = np.searchsorted(axis, high, side="right")
            if i == j:
                raise ValueError("The box contains no grid centers")
            return slice(i, j)

        a, b, c, d = self.box
        return span(info["yh"], c, d), span(info["xh"], a, b)

    def at(self, run, t, region):
        """(region, disc) at output t: the storm's disc and the cells around it, or region as it is."""
        if self.follow is None:
            return region, None
        center = self.follow.centers.get(t)
        got = center and series.region_at(run, dict(region="track", radius=self.follow.radius, offset=(0, 0)), center)
        if not got:
            raise MissingAtTime(self.field, t, "No storm position at this output")
        i0, i1, j0, j1, disc, _ = got
        return np.s_[j0:j1, i0:i1], disc

    def mask(self, fields, t, region, disc=None):
        keep = disc
        for condition in self.conditions:
            a = condition.plane(fields, t)[region]
            valid = np.isfinite(a) & getattr(operator, condition.op)(a, condition.value)
            keep = valid if keep is None else keep & valid
        return keep

    def sample(self, fields, t, region):
        region, disc = self.at(fields.run, t, region)
        plane = self.plane(fields, t)[region]
        keep = self.mask(fields, t, region, disc)
        return plane if keep is None else plane[keep & np.isfinite(plane)]


class Distribution(Region):
    t: int = Field(ge=0)

    def summary(self, fields, region):
        a = self.sample(fields, self.t, region)
        values = a[np.isfinite(a)]
        st = dist.summarize(values)
        if not st["n"]:
            return st
        span = draw.dist_edges([st], bins=1)
        edges = MaxNLocator(nbins=50, steps=[1, 2, 2.5, 5, 10]).tick_values(*span)
        counts, _ = np.histogram(values, bins=edges)
        _, density = draw.dist_kde(st)
        _, cdf = draw.dist_cdf(st)
        return dict(n=st["n"], mean=st["mean"], std=st["std"], lo=st["lo"], hi=st["hi"],
                    span=span.tolist(), edges=edges.tolist(),
                    quartiles=[draw.dist_q(st, p) for p in (0.25, 0.5, 0.75)],
                    whiskers=draw.dist_whiskers(st), counts=counts.tolist(),
                    density=density.tolist(), cdf=cdf.tolist())


class Diagnostic(Region):
    statistic: Literal["min", "max", "mean", "below", "above", "percentile"]
    threshold: FiniteFloat  # (for "percentile": which one, 0 to 100)

    def read_bytes(self, fields):
        return sum(p.read_bytes_of(fields) for p in (self, *self.conditions))

    def compatible(self, fields, baseline):
        return all(spec.field in fields and fields[spec.field].units == baseline[spec.field].units
                   and fields[spec.field].ndim == baseline[spec.field].ndim
                   for spec in (self, *self.conditions))

    def reduce(self, plane):
        if self.statistic in ("below", "above"):
            # Percentage of finite cell centers, not area-weighted on stretched grids.
            valid = plane[np.isfinite(plane)]
            if not valid.size:
                return None
            mask = valid <= self.threshold if self.statistic == "below" else valid >= self.threshold
            return 100 * float(mask.mean())
        if self.statistic == "percentile" and not 0 <= self.threshold <= 100:
            raise ValueError("Choose a percentile from 0 to 100")
        value, _ = series._reduce(plane, self.statistic, self.threshold)
        return value if np.isfinite(value) else None


class Series(Diagnostic):
    start: int = Field(ge=0)
    # Keep legacy Series.model_dump() usable as kwargs for paired requests.
    time_height: bool = Field(default=False, exclude=True)

    def recipe(self, run, fields, region):
        """core.series' recipe that reads exactly the cells of `region` and the levels
        profile() and sample() do, or None: then the planes are read as the maps' are."""
        d = fields[self.field]
        if self.conditions or self.statistic in ("below", "above") or not run.grid:
            return None
        if self.statistic == "percentile" and not 0 <= self.threshold <= 100:
            return None
        r = dict(field=self.field, pct=self.threshold,
                 reduce="pct" if self.statistic == "percentile" else self.statistic)
        mode, value = levels.split(run, self.level)
        if d.ndim == 2:
            r["vmode"] = "2d"
        elif self.time_height or mode == "level":
            if run.terrain:  # (a layer there is cut at heights, not at levels)
                return None
            z0, z1 = (run.z[0] - 1, run.z[-1] + 1) if self.time_height else (run.z[value],) * 2
            r.update(vmode="layer", z0=float(z0), z1=float(z1))
            want = list(range(run.nk)) if self.time_height else [value]
            if series.levels(run, series.normalize(dict(r, region="domain"))) != want:
                return None
        elif mode == "height":
            r.update(vmode="height", z=value)
        else:
            return None
        if self.follow:
            if round(self.follow.radius, 3) != self.follow.radius:
                return None
            r.update(region="track", radius=self.follow.radius)
        elif self.box:
            r.update(region="box", box=self.box)
        else:
            r["region"] = "domain"
        r = series.normalize(r)
        if self.box:  # (the recipe's corners are rounded: the same cells, or not at all)
            got = series.region_at(run, r, None)
            if got is None or got[:4] != (region[1].start, region[1].stop, region[0].start, region[0].stop):
                return None
        return r

    def compute(self, run, fields, region, times, kept, cancelled):
        """{t: value, or a value per level} at the outputs of `times` that core.series can
        make, all at once in the reader processes.  kept: {key: dataset} of the series
        made so far, so that asking again reads nothing."""
        r = self.recipe(run, fields, region)
        if r is None:
            return {}
        key = series.cache_path(run, r)
        centers = self.follow.centers if self.follow else None
        ds = kept.pop(key, None)
        if ds is None:
            ds = series.cached(run, r, centers=centers)
        elif centers is not None:
            series.invalidate_moved(ds, r, centers)
        kept[key] = ds
        while len(kept) > KEPT:
            kept.pop(next(iter(kept)))
        series.compute(run, fields, r, ds, centers, cancelled=cancelled, times=times)
        check_cancelled()
        done = [t for t in times if ds["computed"].values[t]]
        rows = ds["profile" if r["vmode"] == "layer" else "value"].values

        def plain(v):
            return float(v) if np.isfinite(v) else None

        if self.time_height:
            return {t: [plain(v) for v in rows[t]] for t in done}
        return {t: plain(rows[t][0] if r["vmode"] == "layer" else rows[t]) for t in done}

    def profile(self, fields, t, region, nk):
        region, disc = self.at(fields.run, t, region)
        keep = self.mask(fields, t, region, disc)
        values = []
        for k in range(nk):
            check_cancelled()
            try:
                plane = fields.plane(self.field, t, "level", k)[region]
                values.append(self.reduce(plane if keep is None else plane[keep & np.isfinite(plane)]))
            except MissingAtTime:
                values.append(None)
        return values


class Subset(Diagnostic):
    """Evaluate a regional diagnostic at each member's matched output."""
    op: Literal["lt", "le", "gt", "ge"]
    cutoff: FiniteFloat

    def evaluate(self, fields, baseline, t, region):
        if self.follow:
            raise ValueError("A member filter needs a fixed region")
        if not self.compatible(fields, baseline):
            return dict(status="incompatible diagnostic")
        value = self.reduce(self.sample(fields, t, region))
        if value is None:
            return dict(status="no finite samples")
        keep = getattr(operator, self.op)(value, self.cutoff)
        return dict(status="included" if keep else "excluded", value=value)


class PairedSeries(Series):
    time_height: bool = False
    reference_id: str
    reference_t: int | None = Field(default=None, ge=0)
    events: list[int] | None = None
    percent: bool


class EnsembleSeries(Series):
    ensemble_id: str
    events: list[int] | None = None
    subset: Subset | None = None
    minimum: int = Field(ge=1)
    center: Literal["mean", "median"]
    band: Literal["none", "p10p90", "p25p75", "minmax"]

    def summarize(self, rows):
        values = np.asarray(rows, dtype=float)
        count = np.isfinite(values).sum(axis=0)
        center, low, high = series.band(values, self.band, self.center)

        def masked(line):
            return [float(v) if n >= self.minimum and np.isfinite(v) else None
                    for n, v in zip(count, line)]

        result = dict(members=rows, values=masked(center), counts=count.tolist())
        if self.band != "none":
            result.update(low=masked(low), high=masked(high))
        return result
