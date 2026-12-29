// Reusable layer groups (Topic 5.1): a named set of map 1's layers, kept in the
// browser as an application preference and applied through the ordinary query.
import { windList, type Contour, type MapQuery, type RunInfo } from "../shared/api";
import { clampLevel, type Level } from "../shared/level";
import { validBands, validContourStyle } from "./explore";

type Run = Pick<RunInfo, "fields" | "z" | "nk" | "wind_frames"|"vectors">;
export type LayerGroup = Pick<MapQuery, "fill" | "bounds" | "cmap" | "log" | "overlays" | "contour" | "levels" | "contourStyle" | "contours" | "wind" | "winds" | "bands"> & {
  name: string; fz?: number; cz?: number; fk: Level; ck: Level;
};

const KEY = "atmo3d.layerGroups";

export function loadGroups(storage: Pick<Storage, "getItem"> = localStorage): LayerGroup[] {
  try {
    const groups = JSON.parse(storage.getItem(KEY) ?? "[]");
    return Array.isArray(groups) ? groups.filter(g => g && typeof g.name === "string" && typeof g.fill === "string") : [];
  } catch { return []; }
}

export function saveGroups(groups: LayerGroup[], storage: Pick<Storage, "setItem"> = localStorage) {
  storage.setItem(KEY, JSON.stringify(groups));
}

export function groupOf(name: string, q: MapQuery, run: Pick<RunInfo, "z">): LayerGroup {
  const { fill, fk, bounds, cmap, log, overlays, contour, ck, levels, contourStyle, contours, wind, winds, bands } = q;
  const km = (k: Level) => typeof k === "number" ? run.z?.[k] : undefined;
  return structuredClone({ name, fill, fk, fz: km(fk), bounds, cmap, log, overlays, contour, ck, cz: km(ck), levels, contourStyle,
    contours: contours?.map(c => ({ ...c, z: km(c.k) })), wind, winds, bands });
}

const nearest = (z: number[], km: number) => z.reduce((b, v, i) => Math.abs(v - km) < Math.abs(z[b] - km) ? i : b, 0);

/** q with the group's layers, levels matched by height; or the names this run lacks. */
export function applyGroup(group: LayerGroup, q: MapQuery, run: Run): MapQuery | string[] {
  const has = (name: string) => run.fields.some(f => f.name === name);
  const missing = [group.fill, ...group.overlays?.map(o => o.field) ?? [], ...group.contour ? [group.contour] : [],
    ...group.contours?.map(c => c.field) ?? []]
    .filter(name => !has(name));
  for (const w of windList(group)) {
    if (!run.wind_frames?.includes(w.frame) && w.frame !== "storm") missing.push("wind (" + w.frame + ")");
    if (w.vector && !run.vectors?.some(v => v.key === w.vector)) missing.push("vector (" + w.vector + ")");
  }
  if (missing.length) return [...new Set(missing)];
  const level = (k: Level, km?: number) => typeof k === "number" && run.z && km !== undefined ? nearest(run.z, km) : clampLevel(k, run.nk);
  const fk = level(group.fk, group.fz), ck = level(group.ck, group.cz);
  const moved = typeof fk === "number" && typeof group.fk === "number" ? fk - group.fk : 0;
  const shift = (k: Level) => clampLevel(typeof k === "number" ? k + moved : k, run.nk); // (others keep their offset from the fill)
  return { ...q, analysis: undefined, fill: group.fill, fk, bounds: group.bounds, cmap: group.cmap, log: group.log,
    overlays: group.overlays?.map(o => ({ ...o, k: shift(o.k) })), contour: group.contour, ck, levels: group.levels,
    contourStyle: validContourStyle(group.contourStyle) ? group.contourStyle : undefined,
    contours: group.contour ? group.contours?.slice(0, 4).map(({ field, k, z, levels, style }: Contour & { z?: number }) =>
      ({ field, k: level(k, z), levels, style: validContourStyle(style) ? style : undefined })) : undefined,
    wind: group.wind && { ...group.wind, k: shift(group.wind.k) }, winds: group.winds?.map(w => ({ ...w, k: shift(w.k) })), bands: validBands(group.bands) ? group.bands : undefined };
}
