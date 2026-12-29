// Explore's views as the Figures Studio takes them (api/sending.py): what each shows now, by value.
import { type MapData, type MapQuery, type ParcelSet, type RunInfo } from "./api";
import type { Camera } from "../explore/explore";
import { surfaces } from "./Layers";
import { displayOf, heights } from "./parcelData";
import type { Chart } from "../explore/Regional";
import type { sampleAt, Sample } from "../explore/Soundings";
import type { Track } from "../explore/Tracking";

/** Where a view goes: a figure of its own, one panel more in the open one, or a panel's place. */
export type SendTo = "new" | "add" | number;
export type Storm = { name: string; track: Track };
type At = { t: number; time: number; track?: ReturnType<typeof stormTrack> };

export const stormTrack = (storm?: Storm) => storm && Object.keys(storm.track).length
  ? { name: storm.name, fixes: Object.fromEntries(Object.entries(storm.track).map(([t, { x, y }]) => [t, { x, y }])) } : undefined;

/** The parcel sets drawn, the active one first: each by its exact ids, at parcel time `sample`. */
export const parcelLayers = (active: ParcelSet | undefined, compared: ParcelSet[], sample: number) =>
  [...active && !displayOf(active).hidden ? [active] : [], ...compared].map(set => {
    const { color } = displayOf(set);
    return { name: set.name, ids: set.ids.slice(), selected: set.time, sample, ...color === "height" ? {} : { color: heights[color] } };
  });

export function sectionView(at: At, data: Pick<MapData, "section">, line: number[], q: MapQuery) {
  const { section } = data, style = q.sectionStyle ?? {};
  if (!section || section.top === undefined) throw Error("Wait for the section to finish drawing.");
  if (style.minus?.source && style.minus.t === undefined && q.comparison?.events)
    throw Error("Choose a fixed comparison time for the section to send it.");
  return { kind: "section", ...at, line: [...line], field: section.field, top: section.top, cmap: section.cmap, style,
    shown: { lo: section.lo, hi: section.hi }, fills: (section.fills ?? []).map(({ lo, hi }) => ({ lo, hi })),
    contours: (section.contours ?? []).map(({ levels }) => ({ levels })) };
}

export function soundingsView(at: At, points: ReturnType<typeof sampleAt>[], look?: { parcel: string; storm: string }) {
  const gap = points.find(p => p.gap);
  if (gap) throw Error(gap.gap + ". Change time or sampling mode.");
  return { kind: "soundings", ...at, parcel: look?.parcel ?? "ml", motion: look?.storm ?? "rm",
    points: points.map(({ t, x, y, box }: Sample) => ({ t, x, y, box })) };
}

/** Plots by how each was made; `made` is missing on those of an older saved Explore file. */
export function plotsView(at: At, charts: Chart[]) {
  const plots = charts.map(c => {
    if (!c.made) throw Error("This plot comes from an older saved file. Compute it again to send it.");
    const { storm: _, t: __, ...made } = c.made;
    return { ...made, title: c.title, values: made.what === "series" && "values" in c ? c.values : [] };
  });
  const first = charts[0].made!, follow = charts.find(c => c.made?.follow)?.made;
  return { kind: "plots", ...at, ...first.what === "distribution" ? first.t : {}, plots,
    track: follow?.follow ? { name: follow.storm ?? "", fixes: follow.follow.fixes } : undefined };
}
/** What the Figures list offers of the plots: each, and all the time series in one panel. */
export function plotChoices(charts: Chart[]): { label: string; charts: Chart[] }[] {
  const lines = charts.filter(c => c.made?.what === "series");
  return [...lines.length > 1 ? [{ label: `All ${lines.length} time series, one panel`, charts: lines.slice(0, 12).reverse() }] : [],
    ...charts.map(c => ({ label: c.title, charts: [c] }))];
}

export function sceneView(at: At, q: MapQuery, camera: Camera, parcels: ReturnType<typeof parcelLayers>) {
  return { kind: "scene", ...at, box: q.sceneBox, ztop: q.ztop ?? 15, exag: q.exag ?? 1, smooth: q.sigma ?? 0.5, res: q.res ?? 0,
    surfaces: surfaces(q).map(({ field, iso, color, opacity, mask }) => ({ field, iso, color, opacity, mask })),
    volume: q.volume, floor: q.floor || undefined, floor_z: q.floorZ ?? 0, arrows: q.arrows || undefined, arrow_ref: q.arrowRef ?? 20,
    stream: q.stream && { ...q.stream, top: q.ztop ?? 15 }, parcels, camera };
}

/** A track a figure keeps ([time (s), x, y]), compared with a storm's fixes now. */
export function moved(points: [number, number, number][], track: Track, times: RunInfo["times"]) {
  const now = Object.entries(track);
  return now.length !== points.length || now.some(([t, { x, y }]) =>
    !points.some(p => p[0] === times[Number(t)] && Math.abs(p[1] - x) < 2e-4 && Math.abs(p[2] - y) < 2e-4));
}
