"""What the inspector shows at a place: which schema rows a place
has and which tool they are under, what a setting inherits and how it is taken back, the levels an
edit can be made at, and where a setting is found.  Used by api/inspector.py."""

from .. import draw as figdraw, schema as S
from ..choices import ANN_FRONTS, ANN_KINDS
from ..kinds import KINDS
from ..schema import KEEP, where as W
from ..schema.where import Where
from . import nodes
from . import lines

# ------------------------------------------------------------ which rows a place has
ITEMS = {"runs[]": "run", "annotations[]": "annotation", "insets[]": "inset",
         "sections[]": "section", "panels[]": "panel"}


def part_of(row):
    """What part of the figure a row is a setting of: look, layer, scene item, or the
    document's own (figure, run, annotation, panel, inset, section)."""
    if row.types:
        return "layer"
    if row.key.startswith("look."):
        return "scene item" if "[]" in row.key else "look"
    head = row.key.partition(".")[0]
    return ITEMS.get(head, "figure")


def rows_at(doc, where, part=None):
    """The rows a drawer shows at `where`: a layer's (where.layer), a list item's (where.item;
    part: "run", "annotation", "section", or a scene's list, "scene:isos"), or (part None) the
    look and the document's own of its level."""
    kind = W.kind_at(doc, where)
    if where.layer is not None:
        t = W.layer_type(W.layer_at(doc, where))
        return [r for r in S.ROWS if r.types and t in r.types and r.at(where.level)
                and (kind is None or kind in r.kinds)]
    if part is None:
        part = {"inset": "inset"}.get(where.level, "look")
    want = {"look": ("look", "panel" if where.level == "panel" else "figure"),
            "inset": ("look", "inset")}.get(part, ("scene item",) if str(part).startswith(
                "scene:") else (part,))
    out = []
    for r in S.ROWS:
        p = part_of(r)
        if p not in want or not r.at(where.level):
            continue
        if p == "figure" and where.level != "figure":
            continue
        if kind is not None and where.level != "figure" and kind not in r.kinds:
            continue
        if p == "scene item" and f".{str(part)[6:]}[]." not in r.key:
            continue
        out.append(r)
    return out


def same(a, b):
    """Whether two control values read the same: every blank is one, a number whatever its
    type."""
    blank = (None, "", [], ())
    if a in blank or b in blank:
        return a in blank and b in blank
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        pass
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return list(a) == list(b)
    return a == b


def is_top(row, where):
    """Row has nothing to inherit from at `where`: the figure's look, or a kind's own block at
    the kind."""
    if row.key.startswith("code.") and where.level == "figure":
        return True  # (your own code: the figure's look too)
    if not row.key.startswith("look.") or row.writer == "scene" or "[]" in row.key:
        return False
    if where.level == "figure":
        return True
    return where.level == "kind" and where.layer is None and W.kind_block(row.block[0])


def _raw(key):
    """A row of a look key no row has (what another row writes beside its own)."""
    return S.Row(key, "", None, "", as_=S.RAW)


# ------------------------------------------------------------ what a setting inherits
def new_value(row, where, fallback):
    """What a new figure (fallback: its look, spec.fresh_look) shows for row here (KEEP: none)."""
    if fallback is None:
        return KEEP
    return W.value(fallback, row, Where(where.level, where.kind))


def differs_from_new(doc, row, where, fallback):
    """At the top (is_top): whether row differs from a new figure's."""
    if not is_top(row, where) or fallback is None:
        return False
    new = new_value(row, where, fallback)
    if new is KEEP:
        return False
    for level, key, by_hand in row.also:  # (it follows something until set by hand:
        if level == where.level and not same(  # letters, the panel count)
                W.saved(doc, _raw(key), where), by_hand):
            return False
    try:
        now = W.value(doc, row, where)
    except Exception:  # noqa: BLE001  (an odd value: not counted)
        return False
    return now is not KEEP and not same(now, new)


def back(doc, r, where, fallback):
    """Row r at its top: a new figure's value (else its default); below: what it inherits."""
    if is_top(r, where):
        new = new_value(r, where, fallback)
        if new is KEEP and r.default is not KEEP and not r.packed:
            new = r.as_.show(r.default)
        if new is not KEEP and S.offered(r, doc, where):
            W.write(doc, r, where, new)
            for level, key, _ in r.also:  # (what it follows, as a new figure has it)
                if level == where.level and fallback is not None:
                    was = W.saved(fallback, _raw(key), Where(where.level, where.kind))
                    if was is not KEEP:
                        W.put(doc, _raw(key), where, was)
        return
    if where.level == "figure" or where.layer is not None and where.level == "kind":
        if r.default is not KEEP and not r.packed and S.offered(r, doc, where):
            W.write(doc, r, where, r.as_.show(r.default))
        return
    W.take_back(doc, r, where)


# ------------------------------------------------------------ the tools of the rail
TOOLS = (
    ("layout", "Layout", "layout-grid", "The figure's size and grid, the panels' places, titles "
                                        "and types; adding and filling panels"),
    ("layers", "Layers", "stack-2", "What the panels draw: the layers all panels of a kind "
                                    "share, and a panel's own"),
    ("look", "Look", "palette", "Fonts, axes, colorbars, legends, panel labels: the look, for "
                                "the figure, a kind of panel or one panel"),
    ("marks", "Marks", "pencil", "Annotations, section lines, the contour key and the maximum "
                                 "and minimum marks"),
    ("times", "Times", "clock", "Each panel's run and time; animation"),
    ("runs", "Runs", "database", "The runs the figure shows: their labels, colours, time zeros "
                                 "and storm tracks"))
TITLES = {key: label for key, label, _, _ in TOOLS}
LAYOUT = {"Figure", "Grid", "Spacing", "Panel", "Where it sits", "Area", "Region and resolution"}
MARKS = {"Annotations", "Contour key", "Maximum and minimum"}
SECTIONS = {"Section line", "Floor", "Volume", "Streamlines"}  # (what cross-sections, scenes show: Layers)
TIMES = {"Animation"}
TIMES_KEYS = {"panels[].run", "panels[].time_s"}
ELSEWHERE = {"Export"}  # (the Export dialog's)


def tool_of(row):
    """The rail tool a schema row is shown in (None: the Export dialog's)."""
    part = part_of(row)
    if row.types or part == "scene item" or row.section in SECTIONS:
        return "layers"
    if row.key in TIMES_KEYS or row.section in TIMES:
        return "times"
    if part == "run":
        return "runs"
    if row.section in ELSEWHERE:
        return None
    if row.section in LAYOUT:
        return "layout"
    if row.section in MARKS:
        return "marks"
    return "look"


def rows_for(doc, where, tool, part=None):
    """The rows of a tool at a place."""
    return [r for r in rows_at(doc, where, part) if tool_of(r) == tool]


def ann_name(a):
    kind = next((k for k, v in ANN_KINDS.items() if v == a.get("kind")), a.get("kind", ""))
    if a.get("kind") == "front":
        kind = next((k for k, v in ANN_FRONTS.items() if v == a.get("front")), kind)
    text, at = str(a.get("text") or "").strip(), a.get("time_s")
    when = {"hold": "from", "once": "at"}.get(a.get("show")) if at is not None else None
    return (f"{kind}: “{text[:30]}”" if text else kind) + (f", {when} {at / 60:g} min" if when else "")


# ------------------------------------------------------------ the levels an edit is made at
def kind_of(doc, node):
    """The kind of panel a node speaks for (None: the figure)."""
    if node.startswith(nodes.KIND_PREFIX):
        return node.partition(":")[2]
    if nodes.is_line(node):
        return lines.kind_of(doc, node)
    p = nodes.panel_of(doc, node)
    return None if p is None else p["kind"]


def where_of(doc, node):
    """The schema's place of a node: the figure (and the runs), a kind, a panel, an inset, or
    a layer of a panel (by its place in the panel's layers)."""
    kind = kind_of(doc, node)
    if node.startswith(nodes.KIND_PREFIX):
        return Where("kind", kind)
    if nodes.is_line(node):
        ids = spread(doc, node)
        return ids[0] if ids else Where()
    p = nodes.panel_of(doc, node)
    if p is None:
        return Where()
    if node.startswith("inset:"):
        return Where("inset", kind, p["id"], int(node.rsplit(":", 1)[1]))
    if node.startswith("layer:"):
        return Where("panel", kind, p["id"], layer=int(node.rsplit(":", 1)[1]))
    return Where("panel", kind, p["id"])


def spread(doc, node):
    """The places an edit at node is written to: a row or column's, one for each of its panels
    of its kind (lines.members); any other node's, its own."""
    if not nodes.is_line(node):
        return [where_of(doc, node)]
    kind = lines.kind_of(doc, node)
    return [Where("panel", kind, pid) for pid in lines.members(doc, node)]


def deeper(node):
    """Whether a node is below a kind: a row or column, a panel, its inset or one of its
    layers."""
    return node.split(":", 1)[0] in ("panel", "inset", "layer", "row", "col")


def ladder(doc, node, last=None):
    """[(label, node)] the switch offers: the figure, All <kind> for each kind, then the panel
    of `node` (or of `last`, the last panel, inset or layer picked, while it is there) with its
    inset or layer."""
    panels = nodes.in_order(doc)
    out = [("Figure", nodes.FIGURE)]
    for kind in dict.fromkeys(p["kind"] for p in panels):
        n = sum(p["kind"] == kind for p in panels)
        out.append((f"All {nodes.kind_name(kind, n)}", f"{nodes.KIND_PREFIX}{kind}"))
    low = node if deeper(node) else last
    if low is None or not deeper(low) or not nodes.still_there(doc, low):
        return out
    if nodes.is_line(low):
        names = nodes.letters(doc)
        ids = lines.members(doc, low)
        return out + [(f"{lines.name(low)} · {', '.join(names[i] for i in ids)}", low)]
    p = nodes.panel_of(doc, low)
    out.append((f"Panel {nodes.letters(doc)[p['id']]}", f"panel:{p['id']}"))
    if low.startswith("inset:"):
        at = [int(i["id"]) for i in p.get("insets") or []].index(int(low.rsplit(":", 1)[1]))
        out.append((f"Inset {at + 1}", low))
    elif low.startswith("layer:"):
        j = int(low.rsplit(":", 1)[1])
        lay = figdraw.panel_layers(doc, p)[j][1]
        out.append((f"Layer: {nodes.layer_name(lay)}", low))
    return out


def reach(doc, node):
    """What an edit made at node reaches, in words (the old inspector's line)."""
    return nodes.scope(doc, node)


def section_kind(doc):
    """The kind a section's drawer speaks for (its rows are cross-sections' and plan views')."""
    kinds = {p["kind"] for p in doc.get("panels") or []}
    return "xsec" if "xsec" in kinds else "plan"


def node_of(doc, where, part):
    """The node a place is picked at, and the fold of a list to open there (or None)."""
    if where.level == "kind":
        if where.layer is not None:
            return nodes.KIND_PREFIX + where.kind, f"s:{where.layer}"
        if part == "section":
            return nodes.KIND_PREFIX + section_kind(doc), f"sec:{where.item}"
        return nodes.KIND_PREFIX + where.kind, None
    if where.level == "panel":
        if where.layer is not None:
            return f"layer:{where.pid}:{where.layer}", None
        return f"panel:{where.pid}", None
    if where.level == "inset":
        return f"inset:{where.pid}:{where.iid}", None
    if part == "run":
        return nodes.RUNS, None
    if part == "annotation":
        return nodes.FIGURE, f"ann:{where.item}"
    return nodes.FIGURE, None


# ------------------------------------------------------------ Find
def places(doc, row):
    """Where in figure doc the row can be set: every place it is offered at."""
    kinds = list(dict.fromkeys(p["kind"] for p in doc.get("panels") or []))
    panels = doc.get("panels") or []
    out = []
    if row.types:
        for lid, lay in (doc.get("layers") or {}).items():
            for k in kinds:
                out.append(Where("kind", k, layer=lid))
        for p in panels:
            for j, _ in enumerate(figdraw.panel_layers(doc, p)):
                out.append(Where("panel", p["kind"], p["id"], layer=j))
    else:
        part = part_of(row)
        if part in ("look", "figure"):
            out += [Where("figure")] + [Where("kind", k) for k in kinds]
            out += [Where("panel", p["kind"], p["id"]) for p in panels]
            out += [Where("inset", p["kind"], p["id"], i["id"]) for p in panels
                    for i in p.get("insets") or []]
        elif part == "run":
            out += [Where("figure", item=r["id"]) for r in doc.get("runs") or []]
        elif part == "annotation":
            out += [Where("figure", item=n) for n, _ in enumerate(doc.get("annotations") or [])]
        elif part == "panel":
            out += [Where("panel", p["kind"], p["id"]) for p in panels]
        elif part == "inset":
            out += [Where("inset", p["kind"], p["id"], i["id"]) for p in panels
                    for i in p.get("insets") or []]
        elif part == "section":
            out += [Where("kind", k, item=sid) for sid in doc.get("sections") or {}
                    for k in kinds if k in ("plan", "xsec")]
    keep = []
    for w in out:
        try:
            if S.offered(row, doc, w):
                keep.append(w)
        except (KeyError, IndexError, TypeError):  # (a layer of another kind's panels)
            continue
    return keep


def hits(doc, words):
    """[(row, its places in doc)] of the rows matching `words`, of the figure's kinds, that it
    has a place for."""
    kinds = tuple(dict.fromkeys(p["kind"] for p in doc.get("panels") or [])) or S.ALL
    out = []
    for r in S.search(words, kinds):
        at = places(doc, r)
        if at:
            out.append((r, at))
    return out


def place_words(doc, w):
    """A place in words: the figure, all plan views, panel b, its inset, a layer of panel b."""
    letters = nodes.letters(doc) if doc.get("panels") else {}
    if w.level == "figure":
        return "the figure"
    if w.level == "kind":
        name = KINDS[w.kind].name if w.kind in KINDS else w.kind
        return f"all {name}" + (" (a shared layer)" if w.layer is not None else "")
    at = f"panel {letters.get(w.pid, w.pid)}"
    if w.level == "inset":
        return f"the inset of {at}"
    return f"a layer of {at}" if w.layer is not None else at
