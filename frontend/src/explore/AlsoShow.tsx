// "Also show on…" on a contour or vector card: copies that layer to the views ticked. Each copy
// is then the view's own; ticking again after a change updates it.
import { CONTOUR_STYLE, MAX_CONTOURS, MAX_WINDS, windList, withWinds, type Contour, type MapQuery, type RunInfo, type Wind } from "../shared/api";
import { surfaces } from "../shared/Layers";
import { validLevels } from "./explore";
import { contourList, panelQuery, panels, updatePanel, withContours } from "./workspace";
import { WIND_COLOR } from "../shared/wind";

// A section's layers have no level: on a map they take the level of its fill.
type Free<T extends { k: unknown }> = Omit<T, "k"> & Partial<Pick<T, "k">>;
/** The layer to copy, with the other layers of its kind in the same view. */
export type Copied = { contour: Free<Contour>; others: Free<Contour>[] } | { wind: Free<Wind>; others: Free<Wind>[] };
/** A view: a map's index (0-3), the cross section or the 3D view. */
export type Target = number | "section" | "scene";
type Context = { run: RunInfo; frames: string[]; sectionDraft: boolean }; // (sectionDraft: section edits not applied yet)

export const SECTION_LAYERS = 3; // (api/sections.py SectionStyle)

const contourText = (c: Contour) => {
  const s = c.style ?? CONTOUR_STYLE;
  return JSON.stringify([c.field, c.k, c.levels || "auto", s.color, s.lw, s.neg_dashed, s.clabel]);
};
const windText = (w: Wind) => JSON.stringify([w.vector, w.vector ? "" : w.frame, w.k, w.style, w.ref, w.color ?? WIND_COLOR, w.density ?? 1]);

/** list with item added, or put in place of its earlier copy: the entry with the same key that is
 * not itself a copy of another of the source's layers. Is it there already (shown), list without it. */
function place<T>(list: T[], item: T, others: T[], text: (x: T) => string, key: (x: T) => string, max: number) {
  if (list.some(x => text(x) === text(item))) return { list: list.filter(x => text(x) !== text(item)), shown: true };
  const at = list.findIndex(x => key(x) === key(item) && !others.some(o => text(o) === text(x)));
  if (at >= 0) return { list: list.map((x, i) => i === at ? item : x), replaced: true, shown: false };
  return list.length >= max ? "full" : { list: [...list, item], shown: false };
}

/** q with these contours on map `index`. */
export function setMapContours(q: MapQuery, index: number, list: Contour[]): MapQuery {
  const map = panelQuery(q, index), next = withContours(map, list);
  // (map 2 and the 3D surface keep their own fields when map 1's first contour changes field)
  return updatePanel(q, index, next.contour === map.contour ? next :
    { ...next, surfaces: q.scene ? surfaces(q) : q.surfaces, second: panels(q)[0] });
}

/** q with the layer on that view too and what that replaces; if it is there already (shown), q without it; or {no: why not}. */
export function copyTo(q: MapQuery, to: Target, layer: Copied, { run, frames, sectionDraft }: Context):
    { q: MapQuery; note?: string; shown?: boolean } | { no: string } {
  if ("contour" in layer && !validLevels(layer.contour.levels)) return { no: "correct the levels first" };
  if ("wind" in layer && layer.wind.ref !== undefined && !(layer.wind.ref >= (layer.wind.vector ? Number.MIN_VALUE : .01)))
    return { no: "correct the reference arrow first" };
  if (to === "section" && sectionDraft) return { no: "apply or reset the section's edits first" };
  if (typeof to === "number") {
    const map = panelQuery(q, to), foreign = !!to && !!panels(q)[to - 1]?.folder;
    const done = (next: MapQuery, put: { shown: boolean; replaced?: boolean }, what: string) => ({ q: next, shown: put.shown,
      note: [put.replaced && "updates its " + what, foreign && "if its dataset has the fields"].filter(Boolean).join(", ") || undefined });
    if ("contour" in layer) {
      const at = (c: Free<Contour>): Contour => ({ ...c, k: c.k ?? map.fk });
      const put = place(contourList(map), at(layer.contour), layer.others.map(at), contourText,
        c => JSON.stringify([c.field, c.k]), MAX_CONTOURS);
      if (put === "full") return { no: `has ${MAX_CONTOURS} contours already` };
      return done(setMapContours(q, to, put.list), put, layer.contour.field + " contour");
    }
    const { wind } = layer;
    if (wind.vector ? !run.vectors?.some(v => v.key === wind.vector) : !frames.includes(wind.frame)) return { no: "not available on maps" };
    const at = (w: Free<Wind>): Wind => ({ ...w, k: w.k ?? (map.fk === "max" || map.fk === "min" ? 0 : map.fk) });
    const put = place(windList(map), at(wind), layer.others.map(at), windText,
      w => JSON.stringify([w.vector, w.vector ? "" : w.frame, w.k]), MAX_WINDS);
    if (put === "full") return { no: `has ${MAX_WINDS} vector layers already` };
    // Maps without layers of their own show map 1's vectors: they keep what they show now.
    const kept = to ? q : panels(q).reduce((next, p, i) => p.layers ? next : updatePanel(next, i + 1, panelQuery(q, i + 1)), q);
    return done(updatePanel(kept, to, withWinds(panelQuery(kept, to), put.list)), put, "vectors");
  }
  if ("contour" in layer) {
    if (to === "scene") return { no: "3D has no contours; add a surface there" };
    const at = (c: Free<Contour>) => ({ field: c.field, levels: c.levels || "auto", color: (c.style ?? CONTOUR_STYLE).color });
    const put = place(q.sectionStyle?.contours ?? [], at(layer.contour), layer.others.map(at),
      c => JSON.stringify([c.field, c.levels, c.color]), c => c.field, SECTION_LAYERS);
    if (put === "full") return { no: `has ${SECTION_LAYERS} contours already` };
    return { q: { ...q, sectionStyle: { ...q.sectionStyle, contours: put.list } }, shown: put.shown,
      note: put.replaced ? `updates its ${layer.contour.field} contour` : undefined };
  }
  const { wind } = layer;
  if (to === "scene") {
    if (wind.vector) return { no: "3D arrows show the wind only" };
    if (!run.scene_layers || !frames.includes(wind.frame)) return { no: "not available in 3D" };
    if (q.arrows === wind.frame && q.arrowRef === wind.ref) return { q: { ...q, arrows: undefined, arrowRef: undefined }, shown: true };
    return { q: { ...q, arrows: wind.frame, arrowRef: wind.ref }, note: "lowest-level arrows" + (q.arrows ? ", replaces its own" : "") };
  }
  const has = (name: string) => run.fields.some(f => f.name === name && f.ndim === 3);
  if (wind.vector && !(wind.vector === "hvort" && has("xvort") && has("yvort"))) return { no: "not available on sections" };
  if (!wind.vector && wind.frame === "storm" && !q.motion) return { no: "needs a storm motion at this time" };
  const old = q.sectionStyle?.vectors, vector = wind.vector ?? "wind";
  if (old?.vector === vector && (wind.vector || old.frame === wind.frame) && old.ref === wind.ref)
    return { q: { ...q, sectionStyle: { ...q.sectionStyle, vectors: undefined } }, shown: true };
  return { q: { ...q, sectionStyle: { ...q.sectionStyle, vectors: { across: 28, ...old, vector, frame: wind.frame, ref: wind.ref } } },
    note: "in-plane arrows" + (old ? ", replaces its vectors" : "") };
}

/** The views to choose from: a tick puts the layer there, taking it away removes it. Nothing while
 * the layer's own view (from) is the only one. */
export function AlsoShow({ q, from, layer, apply, ...context }: {
  q: MapQuery; from: Target; layer: Copied; apply: (q: MapQuery) => void;
} & Context) {
  const views = ([0, ...panels(q).map((_, i) => i + 1), ...q.line ? ["section"] : [], ...q.scene ? ["scene"] : []] as Target[])
    .filter(to => to !== from).map(to => ({ to, result: copyTo(q, to, layer, context) }));
  if (!views.length) return null;
  return <details className="also-show"><summary>Also show on…</summary>
    {views.map(({ to, result }) => {
      const no = "no" in result, note = no ? result.no : result.note;
      return <label key={to}><input type="checkbox" disabled={no} checked={!no && !!result.shown}
        onChange={() => { if (!no) apply(result.q); }} />
        {typeof to === "number" ? "Map " + (to + 1) : to === "section" ? "Cross-section" : "3D"}{note && <small> · {note}</small>}</label>;
    })}
    <small>Each copy can then be changed on its own.</small>
  </details>;
}
