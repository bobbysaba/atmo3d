"""Request-local Explore fill expressions and ground-relative windows."""
import hashlib
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat, StrictInt

from ..core import swath, userfields
from ..core.fields import Fields
from .streams import uniform


class Window(BaseModel, extra="forbid"):
    op: Literal["max", "min", "mean", "sum"]
    t0: FiniteFloat
    t1: FiniteFloat
    every: StrictInt = Field(default=1, ge=1)


class Analysis(BaseModel, extra="forbid"):
    expr: str = Field(default="", max_length=userfields.MAX_EXPR)
    units: str = Field(default="", max_length=64)
    reduce: Window | None = None

    def bind(self, fields, name):
        run = fields.run
        if not run.grid or not (self.expr or self.reduce):
            raise ValueError("Choose an expression or time window on a grid")
        if self.reduce:
            w = self.reduce
            if w.t0 > w.t1 or w.t0 not in run.times or w.t1 not in run.times:
                raise ValueError("Choose available start and end times in order")
            if (run.umove or run.vmove) and not uniform(run):
                raise ValueError("Moving-grid swaths require uniform horizontal spacing")
        if not self.expr:
            return fields, name
        _, inputs = userfields.compile_expr(self.expr)
        # Volume and swath caches are shared across browser sessions.
        key = [self.expr, self.units, *(userfields.chain_digest(n) for n in inputs)]
        name = "explore_" + hashlib.sha256(repr(key).encode()).hexdigest()[:24]
        spec = userfields.normalize(name, dict(label=self.expr, expr=self.expr, units=self.units), "explore")
        if name in fields:
            if fields[name].user and userfields.same(fields[name].user, spec):
                return fields, name
            raise ValueError("Expression name conflicts with an existing field")
        local = Fields(run)
        made, off = local.bind_user([*fields.user_task()["defs"], spec], mark=False)
        if off:
            raise ValueError(off[0][1])
        local.defs.update((d.name, d) for d in made)
        return local, name

    def outputs(self, run, t):
        return swath.window(run, self.reduce.model_dump(), run.times[t]) if self.reduce else []
