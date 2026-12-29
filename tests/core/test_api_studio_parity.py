"""Every Figures setting of 2.6.0 (tests/parity/figures.csv) is offered by the v3 Figures inspector, and
changing it there changes what is shown.

Each part of a figure of every kind of panel is walked: every setting shown is changed, and each switch
and short choice is followed to the settings that only it brings out.  What the settings do to
the picture is the drawing's (test_figure_drawing.py)."""
import copy
import csv
import json
import os

import pytest

pytest.importorskip("fastapi")

HERE = os.path.dirname(__file__)
DEMO = os.path.abspath(os.path.join(HERE, "..", "..", "demo_data", "supercell"))
FEW = 14  # (a longer list is a list of names, not a switch)


def elsewhere(rid, level, kind):
    """Not a row there, in 2.x either, or a table of its own (test_api_studio_doing.py)."""
    if rid.startswith(("layer.extend", "layer.cbar_label", "layer.cbar_ticks")) and "~parcels" not in rid:  # (schema/layer.py: _bar_keys_here)
        return level == "inset" or level == "panel" and kind in ("plan", "xsec", "th")
    if rid in ("layer.barb_len", "layer.barb_units"):  # (a section's barbs are sized as its arrows)
        return kind == "xsec"
    return rid == "layer.edits"


def held(doc):
    """More states of the figure: what some settings wait for before they are offered."""
    p = {q["id"]: q for q in doc["panels"]}
    doc["style"] = dict(time_label=dict(t0_min=5.0))
    sc = doc["kinds"]["scene"]["scene3d"]["parcels"][0]
    sc.update(cvar="w", mark_every=5.0)
    doc["layers"]["l0"]["z_fixed"] = True
    p[0].update(z=2.0, zmode="height")
    for lay in p[0]["layers"]:
        lay.update({"shade": dict(outline="k"), "parcels": dict(cvar="w", mark_every=5.0),
                    "sector": dict(center="point")}.get(lay.get("type"), {}))
    p[4]["layers"][0]["t0_min"] = 5.0
    p[4]["layers"][1].update(t0_min=5.0, each=3, ens="p10-90")
    p[1]["layers"][0] = dict(copy.deepcopy(doc["layers"]["l0"]), ens=dict(runs=["r0", "r1"], stat="prob", threshold=1.0))
    for q in doc["panels"]:
        if q["kind"] == "th":
            q["layers"][0]["t0_min"] = 5.0
        elif q["kind"] == "profile":
            q["layers"][0].update(runs=["r0", "r1"], ens="p10p90")
        elif q["kind"] == "table":
            q["layers"][0]["recipe"].update(field="winterp", vmode="layer")
    p[5]["layers"][0]["own_looks"] = True
    p[6]["layers"][0]["recipe"].update(field="winterp", vmode="layer", z0=0.0, z1=5.0)
    p[11]["layers"][0].update(what="field")
    p[11]["layers"][0]["recipe"].update(region="track", radius=5.0, offset=[0.0, 0.0])
    first = doc["sections"]["s0"]
    doc["sections"] = dict(s0=dict(first, orient="y", pos="fixed"), s1=dict(first, orient="angle", pos="fixed"))
    p[2]["insets"] = [dict(id=8, loc="upper right", size=0.4)]
    doc["annotations"].append(dict(doc["annotations"][0], kind="legend", look="patch"))
    return doc


def layered(doc, F):
    """Every type of layer shared, a panel's own and an inset's own, in maps and in sections."""
    from atmo3d.api import inspector
    import figure_samples as samples
    doc = held(doc)
    p = {q["id"]: q for q in doc["panels"]}
    doc["layers"] = {}
    for pid, kind in ((0, "plan"), (2, "xsec")):
        every = [copy.deepcopy(samples.PARCELS) if t == "parcels" else inspector._new_layer(F, t)
                 for t in inspector.LAYER_TYPES[kind]]
        for lay in every:
            lay.update(dict(shade=dict(outline="k"), parcels=dict(cvar="w", mark_every=5.0)).get(lay["type"], {}))
        every.append(copy.deepcopy(samples.PARCELS))
        every.append(dict(copy.deepcopy(every[0]), ens=dict(runs=["r0", "r1"], stat="prob", threshold=1.0)))
        shared = {f"{kind}{n}": copy.deepcopy(lay) for n, lay in enumerate(every)}
        doc["layers"].update(shared)
        p[pid]["layers"] = [dict(ref=lid, over={}) for lid in shared] + copy.deepcopy(every)
        p[pid]["insets"] = [dict(id=8 + pid, loc="upper right", size=0.4, layers=copy.deepcopy(every))]
    p[2]["cell"], p[0]["cell"] = p[0]["cell"], p[2]["cell"]  # (the section first: the bar they share is its to set)
    doc["panels"] = [p[2], p[0]]
    return doc


def others(r):
    """Values to try in place of the one shown."""
    k, v = r["kind"], r["value"]
    if k == "choice":
        return [x[1] for x in r["options"] if x[1] != v and not x[0].endswith("(this figure's)")]
    if k == "multi":
        o = [x[1] for x in r["options"]]
        return [x for x in (o[:1], o[:2], o[1:2]) if x and x != v]
    if k == "toggle":
        return [not v]
    if k in ("number", "int"):
        by, now = r.get("step") or 1, v if isinstance(v, (int, float)) else r.get("start") or 1
        return [int(x) if k == "int" else x for x in (now + by, now - by, now + 1)
                if r.get("start", x) <= x <= r.get("end", x)]
    if k == "cell":
        return [[r_, c, 1, 1] for r_ in range(6) for c in range(6)]
    if k == "field":
        return [x for x in ("winterp", "dbz", "th") if x != v]
    return {"colour": ["#123456"], "size": [[8.0, 6.0]]}.get(
        k, ["5, 10", "0, 1, 0, 1", "60", "new text", "0 1\n5 2", "1, 2, 1", "1, 1, 2", "1, 2, 1, 1"])


@pytest.fixture(scope="module")
def reg():
    from atmo3d.registry import Registry
    return Registry(None, 1.0, 1)


def start(reg, more=None):
    from atmo3d.api.studio import Studio
    from atmo3d.figures import spec as fg
    import figure_samples as samples
    doc = samples.every_kind()
    for r in doc["runs"]:
        r["path"] = DEMO
    here = Studio(lambda: reg)
    here.use(*reg.get(DEMO))
    if more is layered:
        doc = layered(doc, here.fields(doc))
    here.doc = fg.usable_spec(fg.plain_copy(held(doc) if more is held else doc))
    return here


def nodes_of(doc):
    panels = [f"panel:{p['id']}" for p in doc["panels"]]
    return ["figure", *dict.fromkeys(f"kind:{p['kind']}" for p in doc["panels"]), *panels,
            *(f"inset:{p['id']}:{i['id']}" for p in doc["panels"] for i in p.get("insets") or []), *(f"bar:{p['id']}" for p in doc["panels"] if p["kind"] in ("plan", "xsec", "th"))]


def walk(here, nodes, known, layers):
    """{(setting, level, kind): whether it was changed}, and what could not be: {setting: why}.
    layers: the Layers tabs alone, or all but those; known: (setting, level, kind) shown to change already, and not tried again."""
    from atmo3d.api import exporting, inspector
    from atmo3d.figures import spec as fg
    from atmo3d.figures.edit import places
    from atmo3d.figures.schema.where import Where
    first, done, why = here.doc, {}, {}

    def look(doc, node, tool):
        here.doc = doc
        try:
            if tool == "export":  # (the Export dialog's)
                secs = exporting.shown_rows(here, [r for r in places.rows_at(doc, Where()) if r.section == "Export"])
                groups = [dict(where=vars(Where()), sections=secs)]
            else:
                groups = inspector.inspect(here, node, tool=tool)["groups"]
        finally:
            here.doc = first
        return {(r["id"], json.dumps(g["where"], sort_keys=True)): r for g in groups for s in g["sections"] for r in s["rows"]}

    todo = []
    for node in nodes:
        here.doc = first
        tools = [t for t, _ in inspector.inspect(here, node)["tabs"]] or [""]
        todo += [(first, node, t, 0) for t in tools + ["export"] * (node == "figure") if (t == "layers") == layers]
    while todo:
        doc, node, tool, depth = todo.pop(0)
        for key, r in look(doc, node, tool).items():
            if key in done:
                continue
            place = json.loads(key[1])
            kind = (key[0], place["level"], place["kind"])
            done[key] = kind in known  # (shown to change at another panel of the kind)
            if done[key]:
                continue
            values = others(r)
            switch = r["kind"] in ("toggle", "choice") and len(values) <= FEW and depth < 1
            for v in values:
                if done[key] and not switch:
                    break
                new = here.doc = copy.deepcopy(doc)
                try:
                    inspector.Setting(action="set", at=place, row=key[0], value=v).apply(new, here)
                except ValueError as e:
                    why[key[0]] = str(e)
                    continue
                finally:
                    here.doc = first
                after = look(fg.plain_copy(new), node, tool)
                if key not in after or json.dumps(after[key]["value"]) != json.dumps(r["value"]):
                    done[key] = True
                    known.add(kind)
                if switch and set(after) - set(done):
                    todo.append((fg.plain_copy(new), node, tool, depth + 1))
    out = {}
    for (rid, at), ok in done.items():
        w = json.loads(at)
        k = (rid, w["level"], w["kind"] if w["level"] != "figure" else None)
        out[k] = out.get(k, False) or ok
    return out, why


MAPS = ("plan", "xsec")


@pytest.mark.parametrize("part", ["map layers", "other layers", "the rest"])
def test_every_setting_of_2x_is_offered_and_changes(reg, part):
    """At each level and for each kind of panel that the list gives it."""
    from atmo3d.api import inspector
    from atmo3d.figures import schema as S
    from atmo3d.figures.edit import places
    got, why, known = {}, {}, set()
    layers = part != "the rest"
    for more in (None, held, layered)[:2 if part == "other layers" else 3]:
        here = start(reg, more)
        nodes = [n for n in nodes_of(here.doc) if not layers
                 or (places.where_of(here.doc, n.replace("bar:", "panel:")).kind in MAPS) == (part == "map layers")]
        g, w = walk(here, nodes, known, layers)
        why.update(w)
        for k, ok in g.items():
            got[k] = got.get(k, False) or ok
    with open(os.path.join(HERE, "..", "parity", "figures.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 619
    once = {rid for rid, _, _ in got}
    missing, unchanged = [], []
    for r in rows:
        key, kinds, types = r["key"], r["kinds"].split(), r["layer_types"].split()
        if (key.startswith("layer.") or places.tool_of(S.BY_KEY[key]) == "layers") != layers:
            continue
        if key.startswith(("sections[]", "annotations[]", "runs[]", "look.scene3d.")):
            if layers and key.startswith("sections[]") != (part == "map layers"):
                continue
            # (one thing of the figure's, or an item of the scene's: set in one place)
            missing += [(r["row"], key)] * (key not in once)
            continue
        # (the list names a layer's setting by its key; the table has one for each group of types)
        for t in types or [None]:
            row = S.row_for(key, t)
            assert row is not None, key
            for level in r["levels"].split():
                for kind in [None] if level == "figure" else [k for k in kinds if k in row.kinds]:
                    if layers and (kind in MAPS) != (part == "map layers"):
                        continue
                    if t is not None and t not in inspector.LAYER_TYPES.get(kind, (t,)):
                        continue  # (2.x adds no such layer to these panels)
                    if elsewhere(row.id, level, kind):
                        continue
                    if (row.id, level, kind) not in got:
                        missing.append((r["row"], row.id, level, kind))
                    elif not got[row.id, level, kind]:
                        unchanged.append((row.id, level, kind, why.get(row.id)))
    assert not missing, f"{len(missing)}: {sorted(set(missing))[:60]}"
    # (a list with one thing in it, the figure's one parcel set, has nothing to change to)
    assert {u[0] for u in unchanged} <= {"layer.name", "layer.name~series"}, sorted(set(unchanged))[:60]
