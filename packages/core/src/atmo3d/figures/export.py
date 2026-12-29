"""Saved figures: finding them, and where an autosaved one is kept."""

import os

AUTOSAVE, AUTOSAVE_LAST = "figure.json", "figure_earlier.json"  # (in the cache, by run)


def saved_list(own, root, extra=""):
    """The saved figures (their _src/<name>_spec.json), as (folder, name, spec path, when
    saved): this run's folder `own` first, then the other folders in `root` (the Figures
    setting) and `extra` (the last folder of a figure of several runs); newest first in
    each.  One level of folders: no deep search."""
    dirs = [own]
    try:
        dirs += sorted(e.path for e in os.scandir(root) if e.is_dir() and e.path != own)
    except OSError:
        pass
    if extra and extra not in dirs:
        dirs.append(extra)
    out = []
    for d in dirs:
        try:
            specs = [e for e in os.scandir(os.path.join(d, "_src"))
                     if e.is_file() and e.name.endswith("_spec.json")]
        except OSError:
            continue
        specs = sorted(((e.stat().st_mtime, e) for e in specs), key=lambda x: -x[0])
        head = f"This run ({os.path.basename(d)})" if d == own else os.path.basename(d)
        out += [(head, e.name[:-len("_spec.json")], e.path, when) for when, e in specs]
    return out


def saved_base(spec_path):
    """The "Save as" of a saved figure's spec: <folder>/_src/<name>_spec.json was saved
    as <folder>/<name> (a spec elsewhere: its path without _spec.json)."""
    d, name = os.path.split(spec_path)
    name = name[:-len("_spec.json")] if name.endswith("_spec.json") else \
        os.path.splitext(name)[0]
    if os.path.basename(d) == "_src":
        d = os.path.dirname(d)
    return os.path.join(d, name)
