"""Your fields, edited from Explore's field browser: one definition at a time, checked on
the open run, saved to the user's fields file (core.userfields.fields_path) and applied to
every open run (core.userfields.reload)."""
import json
import os
import shutil
from typing import Literal

from pydantic import BaseModel, Field

from ..core import userfields as U


class Edit(BaseModel):
    action: Literal["check", "save", "delete"]
    name: str = Field(max_length=64)
    previous: str | None = Field(default=None, max_length=64)  # (its name before a rename)
    label: str = Field(default="", max_length=120)
    units: str = Field(default="", max_length=40)
    expr: str = Field(default="", max_length=U.MAX_EXPR)


def _value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(repr(float(x)) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)  # (a JSON string is a TOML basic string)


def file_text(defs):
    """The fields file holding definitions `defs` (only the settings that differ from
    normalize's defaults, so the file stays as short as one written by hand)."""
    blank = U.normalize("x", {"expr": "x"}, "file")
    out = []
    for d in defs:
        out.append(f"[fields.{d['name']}]")
        for k in U.KEYS:
            v = d.get(k)
            if k == "expr" or (v not in (None, "") and v != blank[k]
                               and not (k == "label" and v == d["name"])):
                out.append(f"{k} = {_value(v)}")
        out.append("")
    return "\n".join(out)


def _saved():
    defs, problem = U.read_file(U.fields_path())
    if problem:
        raise ValueError(f"Your fields file cannot be read, so it is not changed: {problem}")
    return defs


def kind(fd):
    if fd.column:
        z0, z1 = fd.layer
        return f"column field (2D, {max(z0, 0):g} km to {'the model top' if z1 is None else f'{z1:g} km'})"
    return f"{fd.ndim}D field"


def apply(F, edit):
    """check: dict(ok, why or kind) of the definition on run F, nothing written. save /
    delete: the file rewritten (the previous one kept as <file>.bak) and reloaded.
    ValueError: why it was refused."""
    defs = _saved()
    gone = {edit.name, edit.previous} - {None}
    others = [d for d in defs if d["name"] not in gone]
    broken = next((d for d in others if d["error"]), None)
    if broken and edit.action != "check":  # (rewriting it would lose what makes it unusable)
        raise ValueError(f"Fix or delete {broken['name']} first: {broken['error']}")
    if edit.action == "delete":
        if edit.name not in {d["name"] for d in defs}:
            raise ValueError(f"{edit.name} is not in your fields file")
        new = others
    else:
        if edit.name != edit.previous and edit.name in {d["name"] for d in defs}:
            raise ValueError(f"You already have a field named {edit.name}")
        before = next((d for d in defs if d["name"] == (edit.previous or edit.name)), {})
        raw = {k: before[k] for k in U.KEYS if before.get(k) not in (None, "")}
        raw.update(label=edit.label.strip() or edit.name, units=edit.units.strip(),
                   expr=edit.expr.strip())
        d = U.normalize(edit.name, raw, "file")
        if d["error"]:
            raise ValueError(d["error"])
        specs = [s for s in U.current() if s["name"] not in gone] + [d]
        made, off = F.bind_user(specs, mark=False)
        why = next((w for s, w in off if s["name"] == d["name"]), None)
        fd = next((m for m in made if m.name == d["name"]), None)
        if why or fd is None:
            if edit.action == "check":
                return dict(ok=False, why=why or "left out")
            raise ValueError(f"Not saved: it {why or 'cannot be made on this run'}")
        if edit.action == "check":
            return dict(ok=True, kind=kind(fd))
        new = [d if s["name"] == (edit.previous or edit.name) else s for s in defs]
        if d not in new:
            new.append(d)
    path = U.fields_path()
    if os.path.isfile(path):
        shutil.copyfile(path, path + ".bak")  # (comments are not kept: the old file stays)
    U.write_file(file_text(new))
    return dict(ok=True, path=path, problems=U.reload())


def field_extras(F):
    """(per-field extras for the run's field list, your saved fields this run cannot
    make): what the browser needs to edit them."""
    extras = {n: dict(expr=d.user["expr"], label=d.user["label"], editable=d.user["source"] == "file")
              for n, d in F.defs.items() if d.user is not None}
    off = [dict(name=u["name"], label=u["label"], units=u["units"], expr=u["expr"] or "", why=why)
           for u, why in F.user_off if isinstance(u, dict) and u.get("source") == "file"]
    return extras, off


def field_aliases(F):
    """name -> other words a search should find it by: the role the reader gave it
    (core.catalog.ROLES: "refl", "reflectivity" for WoFS's REFL_10CM). Reader-defined,
    so no model's names are assumed here."""
    from ..core.catalog import ROLES
    out = {}
    for role, words in ROLES.items():
        name = F.role(role)
        if name is not None:
            out.setdefault(name, []).extend(w for w in (role, words) if w.lower() != name.lower())
    return out


def field_list(F, tracked=False):
    """(the run's fields for the browser, your saved fields this run cannot make).  tracked:
    also those that need a tracked storm, marked so (Explore offers them once it has one)."""
    aliases = field_aliases(F)
    extras, off = field_extras(F)
    fields = [dict(name=n, label=label, group=group, derived=F[n].derived, units=F[n].units, ndim=F[n].ndim,
                   **({"aliases": aliases[n]} if n in aliases else {}),
                   **({"tracked": True} if F[n].storm == "track" else {}),
                   **({"user": extras[n]} if n in extras else {}))
              for group, options in F.groups(tracked=tracked).items() for label, n in options.items()]
    return fields, off
