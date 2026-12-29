// Zoom and pan shared by the plots: + and − keys zoom, 0 resets, as the wheel and a double-click do.
// A window is the visible part of a plot as fractions [left, right, bottom, top]; absent: all of it.
export type PlotWindow = [number, number, number, number];
export const WHOLE: PlotWindow = [0, 1, 0, 1];
const LEAST = 0.02; // (the smallest visible share of an axis)

/** The zoom a key asks for: a factor on the visible span, 0 to reset, undefined for other keys. */
export function zoomKey(e: { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean }): number | undefined {
  if (e.ctrlKey || e.metaKey || e.altKey) return; // (the browser's own page zoom)
  return ({ "+": 1 / 1.3, "=": 1 / 1.3, "-": 1.3, "_": 1.3, "0": 0 } as Record<string, number>)[e.key];
}

function fit(start: number, size: number) {
  const span = Math.min(1, Math.max(LEAST, size)), lo = Math.min(1 - span, Math.max(0, start));
  return [lo, lo + span];
}

/** Zoom by a factor on the span, holding the point at (u, v) of the visible part (v up). */
export function zoomAt([a, b, c, d]: PlotWindow, factor: number, u = 0.5, v = 0.5): PlotWindow {
  const axis = (lo: number, hi: number, at: number) => {
    const span = Math.min(1, Math.max(LEAST, (hi - lo) * factor));
    return fit(lo + at * (hi - lo - span), span);
  };
  return [...axis(a, b, u), ...axis(c, d, v)] as PlotWindow;
}

/** Move the plot by a share of the visible part, as a drag does. */
export function panBy([a, b, c, d]: PlotWindow, du: number, dv: number): PlotWindow {
  return [...fit(a - du * (b - a), b - a), ...fit(c - dv * (d - c), d - c)] as PlotWindow;
}

/** The part of the window between two corners of a drawn box. */
export function boxOf([a, b, c, d]: PlotWindow, [u0, v0]: number[], [u1, v1]: number[]): PlotWindow {
  const axis = (lo: number, hi: number, p: number, q: number) => {
    const [s, t] = [p, q].map(n => Math.min(1, Math.max(0, n))).sort((x, y) => x - y);
    return fit(lo + s * (hi - lo), (t - s) * (hi - lo));
  };
  return [...axis(a, b, u0, u1), ...axis(c, d, v0, v1)] as PlotWindow;
}

/** The window to keep: none once the whole plot shows again. */
export const kept = (w: PlotWindow) => w[1] - w[0] > 0.999 && w[3] - w[2] > 0.999 ? undefined : w;

/** Round values for up to about n axis ticks from lo to hi. */
export function ticks(lo: number, hi: number, n = 4): number[] {
  if (!(hi > lo)) return [lo];
  const raw = (hi - lo) / n, unit = 10 ** Math.floor(Math.log10(raw)), step = unit * ([1, 2, 5, 10].find(m => m * unit >= raw * 0.999) ?? 10);
  const out: number[] = [];
  for (let i = Math.ceil(lo / step - 1e-9); i * step <= hi + step * 1e-9; i++) out.push(Number((i * step).toPrecision(12)));
  return out;
}

export const validWindow = (w: unknown): w is PlotWindow => Array.isArray(w) && w.length === 4 &&
  w.every(v => Number.isFinite(v) && v >= 0 && v <= 1) && w[0] < w[1] && w[2] < w[3];
