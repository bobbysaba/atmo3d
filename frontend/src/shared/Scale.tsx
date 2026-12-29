import { palettes } from "./api";
import { useState } from "react";
import type { Bounds, Layer } from "./api";

export function percentiles(samples: Float32Array): Bounds | undefined {
  const sorted = samples.filter(Number.isFinite).sort();
  const at = (p: number) => {
    const x = p*(sorted.length-1), i = Math.floor(x);
    return sorted[i] + (x-i)*(sorted[Math.ceil(x)]-sorted[i]);
  };
  const low = at(.02), high = at(.98);
  if (low < high) return [low,high];
}

/** The range after typing one end (0 low, 1 high); undefined unless low < high with a finite span. */
export function withEnd([lo, hi]: Bounds, end: 0 | 1, value: number): Bounds | undefined {
  const next: Bounds = end ? [lo, value] : [value, hi];
  return next[0] < next[1] && Number.isFinite(next[1] - next[0]) ? next : undefined;
}

/** One end of a colour range as a number box. Enter applies it, leaving applies a change, Escape keeps the old value. */
export function Limit({ bounds, end, label, apply, start, close, autoFocus }: {
  bounds?: Bounds; end: 0 | 1; label: string; apply: (bounds: Bounds) => void;
  start?: () => void; close?: () => void; autoFocus?: boolean;
}) {
  const now = String(bounds?.[end] ?? "");
  const commit = (input: HTMLInputElement, enter: boolean) => {
    const next = bounds && withEnd(bounds, end, input.valueAsNumber);
    if (enter && !next) {
      input.setCustomValidity("Enter a number " + (end ? "above the minimum." : "below the maximum."));
      input.reportValidity();
      return;
    }
    if (next && (enter || input.value !== now)) apply(next);
    else { input.value = now; input.setCustomValidity(""); }
    close?.();
  };
  return <input key={now} type="number" step="any" aria-label={label} defaultValue={now} disabled={!bounds} autoFocus={autoFocus}
    onFocus={e => { start?.(); e.currentTarget.select(); }}
    onInput={e => e.currentTarget.setCustomValidity("")}
    onBlur={e => commit(e.currentTarget, false)}
    onKeyDown={e => {
      e.stopPropagation();
      if (e.key === "Enter") { e.preventDefault(); commit(e.currentTarget, true); }
      if (e.key === "Escape") { e.currentTarget.value = now; e.currentTarget.blur(); }
    }} />;
}

/** A fill's colorbar in the inspector: palette and limits, applied as they change. layer: the fill on
 * screen, if it is current; bounds and cmap: the saved settings (none: automatic, field default). */
/** log: absent where the fill has no log scale (A and B beside their change). */
export function Scale({ layer, bounds, cmap, log, linked, apply, start }: {
  layer?: Layer; bounds?: Bounds; cmap?: string; log?: boolean; linked: number[];
  apply: (change: { bounds?: Bounds; cmap?: string; log?: true }) => void; start: () => void;
}) {
  const [error, warn] = useState("");
  const shown: Bounds | undefined = bounds ?? (layer?.lo != null && layer.hi != null ? [layer.lo, layer.hi] : undefined);
  const set = (change: { bounds?: Bounds; cmap?: string; log?: true }) => { warn(""); start(); apply(change); };
  return <div className="scale" role="group" aria-label="Colorbar">
    {layer?.palette && <span className="swatch" style={{ backgroundImage: "linear-gradient(to right," + layer.palette.join(",") + ")" }} />}
    <label>Colorbar <select value={cmap ?? ""} onChange={e => set({ cmap: e.target.value || undefined })}>
      <option value="">Field default</option>
      {palettes.map(name => <option key={name}>{name}</option>)}
    </select></label>
    <label>Min <Limit bounds={shown} end={0} label="Colorbar minimum" start={start} apply={bounds => set({ bounds })} /></label>
    <label>Max <Limit bounds={shown} end={1} label="Colorbar maximum" start={start} apply={bounds => set({ bounds })} /></label>
    {layer?.units}
    <button aria-pressed={!bounds} title="Set the limits from the data" onClick={() => set({ bounds: undefined })}>Auto</button>
    <button disabled={!layer} title="Set the limits to the 2nd and 98th percentiles of the values on screen" onClick={() => {
      const next = percentiles(layer!.values);
      if (next) set({ bounds: next });
      else warn("Displayed samples have no spread between these percentiles.");
    }}>2–98%</button>
    {log !== undefined && <button aria-pressed={log} title="Logarithmic colours. With negative values: symmetric, linear near 0"
      onClick={() => set({ log: log ? undefined : true })}>Log</button>}
    {error && <span role="alert">{error}</span>}
    {linked.length > 0 && <small>Also applies to {linked.map(i => "map " + (i + 1)).join(", ")}</small>}
  </div>;
}
