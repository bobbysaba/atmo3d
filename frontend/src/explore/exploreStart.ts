// What Explore starts from: this page's session, the address's settings and the view names.
import type { MapQuery, RunInfo } from "../shared/api";
import { validContours, validContourStyle } from "./explore";
import { validLevel } from "../shared/level";
import type { TileKind } from "./workspace";

// (randomUUID exists only on https and localhost pages; getRandomValues on any page)
export const session = crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
export const MAXPIX = 900; // (v2's default map pixels)
export const FULL = { x: 0, y: 0, w: 100, h: 100 }; // (a view not in the arrangement yet: whole area)
// the bottom-right view (the floating inspector's legend clearance)
export const corner = (r?: { x: number; y: number; w: number; h: number }) => !r || (r.x + r.w > 99.99 && r.y + r.h > 99.99);
export const params = new URLSearchParams(globalThis.location?.search);
const num = (k: string) => (params.has(k) ? Number(params.get(k)) : undefined);
const level = (k: string, nk: number) => {
  const v = params.get(k), n = v && /^\d+$/.test(v) ? Number(v) : v;
  return validLevel(n, nk) ? n : undefined;
};
const json = (k: string) => { try { return JSON.parse(params.get(k) ?? "null") ?? undefined; } catch { return undefined; } };
export const nearest = (z: number[], km: number) =>
  z.reduce((b, v, i) => (Math.abs(v - km) < Math.abs(z[b] - km) ? i : b), 0);

export const TILE_NAMES: Record<TileKind,string> = { section:"Cross-section", sounding:"Soundings", series:"Series", scene:"3D" };
/** A view's name as an export target.  Figures keep it to send a panel again, so "Section" stays. */
export const targetOf = (kind: TileKind) => kind === "section" ? "Section" : TILE_NAMES[kind];
export const TILE_EMPTY: Record<TileKind,string> = {
  section:"Cross section on the rail, then choose A and B on a map.",
  sounding:"Soundings on the rail, then click or drag on a map.",
  series:"Time series & distributions: run a series, profile or histogram to plot it here.",
  scene:"Loading the 3D scene…",
};

/** The first query: the address's settings (a reload keeps them), else the run's defaults. */
export function initialQuery(run: RunInfo): MapQuery {
  const contour = params.get("contour") ?? run.contour, contours = json("contours"), contourStyle = json("contourStyle");
  return { mode: "map", t: params.has("follow") ? run.times.length - 1 : Math.min(num("t") ?? run.start ?? 0, run.times.length - 1),
    fill: params.get("fill") ?? run.fill, fk: level("fk", run.nk) ?? (run.z ? nearest(run.z, 1) : 0),
    contour, ck: level("ck", run.nk) ?? (run.z ? nearest(run.z, 3) : 0), levels: params.get("levels") ?? "5, 15, 25", maxpix: run.maxpix ?? MAXPIX,
    contourStyle: validContourStyle(contourStyle) ? contourStyle : undefined,
    contours: validContours(contours, contour, run) ? contours : undefined };
}
