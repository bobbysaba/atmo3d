"""Editable starting layouts for New figure. No preset is needed to reopen a document."""

import math

from . import spec as fg
from .kinds import KINDS
from .schema.fills import minus_colours
from .shell import docedit as de
from .spec.doc import KIND_KEYS


def evolution_times(run, start):
    """Up to six consecutive outputs. Near the end, include earlier outputs."""
    n = min(6, len(run.times))
    if n < 2:
        raise ValueError("Time evolution needs at least two outputs.")
    first = min(start, len(run.times) - n)
    return [float(t) for t in run.times[first:first + n]]


def validate_height(run, height):
    """Flat grids clamp out-of-range samples to an edge level, which would mislabel the map."""
    if height is None or not math.isfinite(height) or height < 0:
        raise ValueError("Choose a nonnegative height in km.")
    if run.grid and not run.terrain and not run.z[0] <= height <= run.z[-1]:
        raise ValueError(f"Choose a height from {run.z[0]:g} to {run.z[-1]:g} {run.height_units} "
                         f"for {run.name}.")


def difference_issue(a, b, fields, times, zeros):
    """a and b are (run, Fields) pairs, zeros in model minutes and times in seconds."""
    if abs((times[0] - 60 * zeros[0]) - (times[1] - 60 * zeros[1])) > 1.0:
        return "Outputs do not match relative to time zero."
    return fg.comparison_issue(a, b, fields)


def make(ed, layout, fields, height, times, other=None, zeros=(0, 0), reverse=False,
         differences=True):
    """Use the editor's usual new-document defaults, shared layers and time alignment."""
    pairs = [(ed.run, ed.F)]
    if layout == "compare":
        if other is None or other[0].path == ed.run.path:
            raise ValueError("Choose a second run.")
        pairs.append(other)
    if layout == "compare" and (len(times) != 2 or not all(math.isfinite(t) for t in zeros)):
        raise ValueError("Choose both outputs and finite time zeros.")
    if not fields or len(set(fields)) != len(fields):
        raise ValueError("Choose distinct fields.")
    for i, (run, F) in enumerate(pairs):
        if fg.tindex(run, times[i]) is None:
            raise ValueError("An output is missing.")
        for field in fields:
            if field not in F:
                raise ValueError(f"{field} is unavailable in {run.path}. Choose another field.")
            if layout == "section" and F[field].ndim != 3:
                raise ValueError("A section needs a three-dimensional field.")
            if F[field].ndim == 3:
                validate_height(run, height)
    if layout == "compare" and differences:
        issue = difference_issue(*pairs, fields, times, zeros)
        if issue:
            raise ValueError(issue)
    s = ed._blank()
    entries = {r["path"]: r for r in s["runs"]}
    s.update(run=0, runs=[], time_s=times[0], sections=[fg.section_defaults(pos="fixed")])
    s["domain"]["mode"] = "full"
    if layout == "section":
        # Leave room for both endpoint labels inside the plan view.
        x0, x1, _, _ = fg.domain_box(ed.run)
        pad = 0.05 * (x1 - x0)
        s["sections"][0].update(x0=float(x0 + pad), x1=float(x1 - pad))
    for i, (run, _) in enumerate(pairs):
        entry = dict(entries.get(run.path) or fg.run_entry(run))
        entry.pop("outputs_s", None)
        if layout == "compare":
            entry["t0_min"] = zeros[i]
        s["runs"].append(entry)
    doc = ed.shell.new_doc(s)
    doc.update(panels=[], layers={}, size_auto=False)
    doc["style"]["letters"].update(on=True)
    doc["style"]["time_label"].update(fmt="t = {model:g} min")
    doc["style"]["z_label"].update(on=True, fmt="z = {z:g} " + ed.run.height_units)
    ids = [r["id"] for r in doc["runs"]]

    def fill(F, field):
        return fg.layer_defaults("fill", F, field, height if F[field].ndim == 3 else 0.0)

    def panel(row, col, i, ts, lid, title=""):
        lay = doc["layers"][lid]
        z = lay["z"] if pairs[i][1][lay["field"]].ndim == 3 else None
        p = de.add_panel(doc, "plan", (row, col), [dict(ref=lid, over={})],
                         run=ids[i], time_s=ts, z=z, zmode="height", title=title)
        if pairs[i][0].height_units != ed.run.height_units:
            p["opts"] = dict(z_label=dict(fmt="z = {z:g} " + pairs[i][0].height_units))
        return p

    if layout == "compare":
        rows, cols = 2 + int(differences), len(fields)
        control, experiment = (1, 0) if reverse else (0, 1)
        doc["style"]["colorbar"].update(mode="each")
        doc["style"]["run_label"].update(on=False)
        F, G = pairs[control][1], pairs[experiment][1]
        for col, field in enumerate(fields):
            lid = de.new_layer_id(doc)
            doc["layers"][lid] = fill(F, field)
            name = F[field].label if len(F[field].label) <= 20 else field
            panel(0, col, control, times[control], lid, f"Control · {name}")
            if F[field].units != G[field].units or F[field].ndim != G[field].ndim:
                lid = de.new_layer_id(doc)
                doc["layers"][lid] = fill(G, field)
            panel(1, col, experiment, times[experiment], lid, f"Experiment · {name}")
            if differences:
                layer = fill(G, field)
                layer.update(minus=dict(run=ids[control], grid="refuse"), **minus_colours(layer))
                delta = de.new_layer_id(doc)
                doc["layers"][delta] = layer
                panel(2, col, experiment, times[experiment], delta, f"Experiment − control · {name}")
        doc["panels"] = sorted(doc["panels"], key=lambda p: p["cell"])
        doc["suptitle"] = "   ·   ".join(
            f"{role}: {doc['runs'][i]['label']}" for role, i in
            (("Control", control), ("Experiment", experiment)))
    else:
        doc["layers"]["l0"] = fill(ed.F, fields[0])
        if layout == "section":
            rows, cols = 1, 2
            p = panel(0, 0, 0, times[0], "l0", "Plan view")
            p["layers"].append(fg.layer_defaults("line", ed.F))
            de.seed_kind(doc, "xsec", {k: s[k] for k in KIND_KEYS["xsec"] if k in s},
                         KINDS["xsec"].labels)
            section = de.xsec_panel(doc, (0, 1), ids[0], times[0], section=s["sections"][0])
            section["title"] = "Section A–A′"
        else:
            rows = 1 if len(times) <= 3 else 2
            cols = math.ceil(len(times) / rows)
            for n, ts in enumerate(times):
                panel(n // cols, n % cols, 0, ts, "l0")
    doc["grid"] = dict(rows=rows, cols=cols)
    doc["size"] = [8.0, round(min(16, 8.0 * rows / cols + 0.7), 2)]
    de.letters_in_order(doc)
    return doc
