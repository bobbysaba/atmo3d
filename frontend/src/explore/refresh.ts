// How the query carries over when the run gains outputs (Refresh) or another dataset opens.
import type { MapQuery, RunInfo } from "../shared/api";
import { clampLevel, type Level } from "../shared/level";
import { nearest } from "./exploreStart";
import { refreshedHold } from "./workspace";

/** `p` on the refreshed run `next`: the same output where it still exists (`toEnd`: the last),
 * levels within its range; storms, comparisons and ensembles end. */
export function refreshedQuery(p: MapQuery, run: RunInfo, next: RunInfo, toEnd: boolean): MapQuery {
  const index = next.times.indexOf(run.times[p.t]);
  return { ...p, primaryStorm:undefined,relative:undefined, ensemble:undefined, comparison:undefined, t: toEnd ? next.times.length - 1 : index < 0 ? Math.min(p.t, next.times.length - 1) : index,
    wind:p.wind && {...p.wind,k:clampLevel(p.wind.k,next.nk)},
    winds:p.winds?.map(w=>({...w,k:clampLevel(w.k,next.nk)})),
    overlays:p.overlays?.map(o=>({...o,k:clampLevel(o.k,next.nk)})),
    contours:p.contours?.map(c=>({...c,k:clampLevel(c.k,next.nk)})),
    second: p.second && { ...p.second, hold:refreshedHold(p.second.hold,run.times,next.times), storm:undefined,offset:undefined,k: clampLevel(p.second.k,next.nk) },
    extra: p.extra?.map(item => ({ ...item, hold:refreshedHold(item.hold,run.times,next.times), storm:undefined,offset:undefined,k: clampLevel(item.k,next.nk) })),
    fk: clampLevel(p.fk,next.nk), ck: clampLevel(p.ck,next.nk) };
}

/** Set the address settings that open dataset `next` from `q` on `run`: the fill and contours
 * it also has, at the nearest heights (fresh: none, so `next` starts at its defaults). */
export function carryToDataset(params: URLSearchParams, q: MapQuery, run: RunInfo, next: RunInfo, fresh: boolean) {
  for (const key of ["t", "fill", "contour", "fk", "ck", "levels", "contourStyle", "contours"]) params.delete(key);
  if (fresh) return;
  const level = (k: Level) => typeof k === "number" && next.z && run.z ? nearest(next.z, run.z[k]) : clampLevel(k, next.nk);
  for (const key of ["fill", "contour"] as const) {
    const k = key === "fill" ? "fk" : "ck";
    if (!q[key] || next.fields.some((f: RunInfo["fields"][number]) => f.name === q[key] && (key === "fill" || f.ndim === 3))) {
      params.set(key, q[key]);
      if (!next.z === !run.z) params.set(k, String(level(q[k])));
      if (key === "contour") params.set("levels", q.levels);
      if (key === "contour" && q.contour) {
        if (q.contourStyle) params.set("contourStyle", JSON.stringify(q.contourStyle));
        const rest = (!next.z === !run.z ? q.contours ?? [] : []).filter(c => next.fields.some((f: RunInfo["fields"][number]) => f.name === c.field && f.ndim === 3));
        if (rest.length) params.set("contours", JSON.stringify(rest.map(c => ({ ...c, k: level(c.k) }))));
      }
    }
  }
}
