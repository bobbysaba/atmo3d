"""The atmo3d settings file (config.KEYS) as Explore's Settings form edits it."""
from typing import Any

from pydantic import BaseModel

from .. import config


class Values(BaseModel):
    values: dict[str, Any]


def form():
    return dict(path=config.config_path(), exists=config.exists(), error=config.read_error(),
                sections=list(config.SECTIONS),
                keys=[dict(name=k.name, section=k.section, label=k.label, help=k.help,
                           kind=k.kind, restart=k.restart, advanced=k.advanced,
                           value=config.file_value(k.name), source=config.source(k.name),
                           problem=config.check(k.name, config.get(k.name)))
                      for k in config.KEYS])


def save(values):
    """Write `values` (name -> value; the others keep the file's) and reload. ValueError:
    an unknown setting, a value of the wrong type or one that fails its check (nothing
    is written then)."""
    bad = [n for n in values if n not in config.BY_NAME]
    if bad:
        raise ValueError(f"Unknown settings: {', '.join(bad)}")
    problems = []
    for name, v in values.items():
        key = config.BY_NAME[name]
        try:
            v = config._coerce(key, v)
        except (TypeError, ValueError):
            problems.append(f"{key.label}: not a valid value")
            continue
        if msg := config.check(name, v):
            problems.append(f"{key.label}: {msg}")
    if problems:
        raise ValueError("Not saved. " + " ".join(problems))
    config.save(values)
    return form()
