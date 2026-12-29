"""The surface a map layer is on, as one value in requests and saved settings:
  6         model level (or radar sweep) 6
  "1.5km"   1.5 km above ground, interpolated between levels (or through the sweeps)
  "1.5msl"  1.5 km above sea level (a run whose levels follow the terrain)
  "max" "min"  the column's largest / smallest value"""

import re
from typing import Annotated

from pydantic import AfterValidator

_HEIGHT = re.compile(r"(\d{1,3}(?:\.\d{1,4})?)(km|msl)\Z")


def read(value):
    """A level as above from a query's text or a JSON value. ValueError for anything else."""
    if isinstance(value, str):
        if value in ("max", "min") or _HEIGHT.match(value):
            return value
        if not re.fullmatch(r"-?\d{1,9}", value):
            raise ValueError(f"unknown level {value!r}")
        return int(value)
    return value


def _level(value):
    value = read(value)
    if isinstance(value, int) and value < 0:
        raise ValueError("a level cannot be negative")
    return value


Level = Annotated[int | str, AfterValidator(_level)]


def split(run, k):
    """(mode, value) of level k as Fields.plane and a reader's map_plane take them."""
    if not isinstance(k, str):
        return ("level", int(min(max(k, 0), run.nk - 1))) if run.grid else ("sweep", int(k))
    if k in ("max", "min"):
        return "col" + k, 0
    number, unit = _HEIGHT.match(k).groups()
    if unit == "msl" and not run.grid:
        raise ValueError("a radar run's heights are above the radar")
    return "msl" if unit == "msl" else "height", float(number)


def text(run, t, k):
    """What a layer's label says of level k (None: a grid's model level, named by its z)."""
    mode, value = split(run, k)
    if not run.grid:
        return run.level_text(t, mode, value).strip()
    return {"level": None, "colmax": "column max", "colmin": "column min"}.get(
        mode, f"{value:g} km" + (" MSL" if mode == "msl" else " AGL"))
