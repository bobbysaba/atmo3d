"""The fields of all a figure's runs (AllFields), and a track box's path."""

import os
from collections import OrderedDict

from ..core.fields import deriv_def, group_options, split_deriv


def _track_path(value):
    """A track box's text as a full path ("" when blank)."""
    value = (value or "").strip()
    return os.path.abspath(os.path.expanduser(os.path.expandvars(value))) if value else ""


class AllFields:
    """The fields of every run of a figure (the open run's first), for the field
    lists: a field only some runs have is listed too, marked as such (its panels in the
    other runs say they have no such field)."""

    def __init__(self, fields):
        self.defs, self._some = OrderedDict(), set()
        self._fields = list(fields)
        from ..core.catalog import Union
        self.cat = Union(F.cat for F in self._fields)
        for F in fields:
            if hasattr(F, "sync_user"):  # (user fields a figure brought: core.userfields)
                F.sync_user()
            for name, d in F.defs.items():
                self.defs.setdefault(name, d)
        for name in self.defs:
            if any(name not in F for F in fields):
                self._some.add(name)

    def __getitem__(self, name):
        d = self.defs.get(name) if isinstance(name, str) else None
        if d is None:
            op, base = split_deriv(name)
            d = deriv_def(op, self.defs[base]) if op and base in self.defs else None
            if d is None:
                raise KeyError(name)
        return d

    def __contains__(self, name):
        try:
            self[name]
        except KeyError:
            return False
        return True

    def role(self, r):
        """The field playing role r in the first run that has one, else None."""
        return next((n for n in (F.role(r) for F in self._fields) if n), None)

    def groups(self, ndim=None):
        def label(d):
            some = " · not in every run" if d.name in self._some else ""
            return f"{d.label} [{d.name}]{some}"
        # (user fields no run can compute: greyed out, with the first run's reason)
        off, seen = [], set(self.defs)
        for F in self._fields:
            for u, why in getattr(F, "user_off", ()):
                if u["name"] not in seen:
                    seen.add(u["name"])
                    off.append((u, why))
        return group_options(self.defs.values(), ndim, label, off=off)
