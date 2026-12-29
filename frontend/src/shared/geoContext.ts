/** Offline geographic context (GET /api/geo): boundary lines, lat/lon lines, a radar's site
 * and range rings, and lat/lon at the cursor. Lines arrive in grid km, so they are drawn with
 * the map's own view; nothing is reprojected or downloaded here. */
import type { View } from "./map";

export type GeoLayer = { kind: string; label: string; available: boolean; reason?: string;
  shown?: boolean; water?: boolean; empty?: boolean };
type Lines = { x: (number | null)[]; y: (number | null)[] };
export type LonLatTable = { x0: number; x1: number; y0: number; y1: number; n: number; lon: number[]; lat: number[] };
export type GeoContext = {
  supported: boolean; reason?: string; layers: GeoLayer[];
  lines?: Record<string, Lines>;
  graticule?: Lines & { step: number; labels: { x: number; y: number; text: string; edge: string }[] };
  radar?: { name: string; lat: number; lon: number; x: number; y: number; rings: number[] } | null;
  lonlat?: LonLatTable; misfit_km?: number | null;
};
export type GeoStyle = { shown: string[]; graticule: boolean; color: string; width: number };

export const defaultStyle = (geo: GeoContext): GeoStyle => ({
  shown: geo.layers.filter(l => l.available && l.shown).map(l => l.kind),
  graticule: !!geo.supported, color: "#cbd5e1", width: 1,
});

/** A saved style checked against this dataset: unknown or unavailable kinds are dropped. */
export function restoreStyle(geo: GeoContext, saved: unknown): GeoStyle {
  const base = defaultStyle(geo);
  if (!saved || typeof saved !== "object") return base;
  const s = saved as Partial<GeoStyle>;
  const ok = new Set(geo.layers.filter(l => l.available).map(l => l.kind));
  return {
    shown: Array.isArray(s.shown) ? s.shown.filter(k => typeof k === "string" && ok.has(k)) : base.shown,
    graticule: typeof s.graticule === "boolean" ? s.graticule && geo.supported : base.graticule,
    color: typeof s.color === "string" && /^#[0-9a-f]{6}$/i.test(s.color) ? s.color : base.color,
    width: typeof s.width === "number" && s.width >= 0.5 && s.width <= 4 ? s.width : base.width,
  };
}

export async function fetchGeo(source: string, signal?: AbortSignal): Promise<GeoContext> {
  const response = await fetch("api/geo?" + new URLSearchParams({ source_id: source }), { signal });
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail ?? response.statusText);
  return body;
}

/** lon, lat (degrees) at grid km x, y by bilinear lookup, or null outside the table. */
export function lonlatAt(t: LonLatTable, x: number, y: number): [number, number] | null {
  const n = t.n, fx = (x - t.x0) / (t.x1 - t.x0) * (n - 1), fy = (y - t.y0) / (t.y1 - t.y0) * (n - 1);
  if (!(fx >= 0 && fx <= n - 1 && fy >= 0 && fy <= n - 1)) return null;
  const i = Math.min(Math.floor(fx), n - 2), j = Math.min(Math.floor(fy), n - 2), a = fx - i, b = fy - j;
  const g = (v: number[]) => (1 - a) * (1 - b) * v[j * n + i] + a * (1 - b) * v[j * n + i + 1]
    + (1 - a) * b * v[(j + 1) * n + i] + a * b * v[(j + 1) * n + i + 1];
  return [((g(t.lon) + 540) % 360) - 180, g(t.lat)];
}

export function formatLonLat([lon, lat]: [number, number]) {
  return `${Math.abs(lat).toFixed(3)}° ${lat >= 0 ? "N" : "S"}, ${Math.abs(lon).toFixed(3)}° ${lon >= 0 ? "E" : "W"}`;
}

/** The status-bar text for the cursor: lat/lon, or why there is none. */
export function cursorText(geo: GeoContext | null | undefined, x: number, y: number) {
  if (!geo) return "";
  if (!geo.supported || !geo.lonlat) return "No lat/lon: model grid coordinates";
  const ll = lonlatAt(geo.lonlat, x, y);
  return ll ? formatLonLat(ll) : "";
}

function stroke(c: CanvasRenderingContext2D, { x, y }: Lines, X: (a: number) => number, Y: (a: number) => number) {
  c.beginPath();
  let pen = false;
  for (let i = 0; i < x.length; i++) {
    const a = x[i], b = y[i];
    if (a === null || b === null) { pen = false; continue; }
    if (pen) c.lineTo(X(a), Y(b)); else { c.moveTo(X(a), Y(b)); pen = true; }
  }
  c.stroke();
}

/** Draw over the map (after the fill, before contours) in the map's view. */
export function drawGeography(c: CanvasRenderingContext2D, width: number, height: number,
  v: View, geo: GeoContext, style: GeoStyle) {
  if (!geo.supported) return;
  const dpr = window.devicePixelRatio || 1;
  const X = (a: number) => (a - v.x0) * width / (v.x1 - v.x0), Y = (a: number) => (v.y1 - a) * height / (v.y1 - v.y0);
  const shown = new Set(style.shown);
  c.save();
  c.lineJoin = "round";
  if (style.graticule && geo.graticule) {
    c.strokeStyle = "rgba(203,213,225,.28)"; c.lineWidth = dpr; c.setLineDash([4 * dpr, 4 * dpr]);
    stroke(c, geo.graticule, X, Y);
    c.setLineDash([]);
    c.fillStyle = "#a9b8c9"; c.font = `${10 * dpr}px system-ui`;
    for (const l of geo.graticule.labels) {
      c.textAlign = l.edge === "left" ? "left" : "center";
      c.fillText(l.text, X(l.x) + (l.edge === "left" ? 4 * dpr : 0), Y(l.y) - 4 * dpr);
    }
  }
  for (const layer of geo.layers) {
    const lines = geo.lines?.[layer.kind];
    if (!lines || !shown.has(layer.kind)) continue;
    c.strokeStyle = layer.water ? "#7dd3fc" : style.color;
    c.lineWidth = style.width * dpr * (layer.kind === "counties" ? 0.6 : 1);
    stroke(c, lines, X, Y);
  }
  const r = geo.radar;
  if (r && shown.has("radar")) {
    c.strokeStyle = "rgba(250,204,21,.55)"; c.lineWidth = dpr; c.fillStyle = "#facc15";
    c.font = `${10 * dpr}px system-ui`; c.textAlign = "left";
    const k = width / (v.x1 - v.x0);
    for (const km of r.rings) {
      c.beginPath(); c.arc(X(r.x), Y(r.y), km * k, 0, Math.PI * 2); c.stroke();
      c.fillText(`${km} km`, X(r.x) + km * k * Math.SQRT1_2 + 3 * dpr, Y(r.y) - km * k * Math.SQRT1_2);
    }
    c.beginPath(); c.arc(X(r.x), Y(r.y), 4 * dpr, 0, Math.PI * 2); c.fill();
    c.fillText(r.name, X(r.x) + 7 * dpr, Y(r.y) + 4 * dpr);
  }
  c.restore();
}
