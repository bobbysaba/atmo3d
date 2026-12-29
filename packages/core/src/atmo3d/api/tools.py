"""The requests of the tools and sources data types add (core.tools)."""
from typing import Annotated

from pydantic import BaseModel, Field

from ..core import tools
from . import levels

Value = str | int | float | bool | None
Values = Annotated[dict[str, Value], Field(max_length=50)]


class Ask(BaseModel):
    """What to show, or (action given) a press of one of its buttons."""
    key: str
    action: str = ""
    values: Values = {}


class ToolAsk(Ask):
    source: str
    t: int = Field(ge=0)
    field: str = ""
    level: levels.Level = 0
    x: float | None = Field(None, allow_inf_nan=False)
    y: float | None = Field(None, allow_inf_nan=False)


def offered(run):
    return [dict(key=t.key, label=t.label, icon=t.icon, click=t.click) for t in tools.for_run(run)]


def sources():
    return [dict(key=s.key, label=s.label, tip=s.tip) for s in tools.sources()]


def answer(ask, snapshot=None):
    """A tool's (of snapshot's run) or a source's answer: dict(blocks) or an act's result.
    LookupError: no such tool here."""
    if snapshot is None:
        item = next((s for s in tools.sources() if s.key == ask.key), None)
    else:
        item = next((t for t in tools.for_run(snapshot.run) if t.key == ask.key), None)
    if item is None or (ask.action and item.act is None):
        raise LookupError("This tool is not offered here")
    if ask.action:
        head = () if snapshot is None else (snapshot.run,)
        return item.act(*head, ask.action, ask.values) or {}
    if snapshot is None:
        return dict(blocks=item.show(ask.values))
    if (ask.x is None) != (ask.y is None):
        raise ValueError("a map point is x and y")
    mode, level = levels.split(snapshot.run, ask.level)
    return dict(blocks=item.show(snapshot.run, snapshot.fields, dict(
        t=ask.t, field=ask.field, mode=mode, level=level, x=ask.x, y=ask.y, values=ask.values)))
