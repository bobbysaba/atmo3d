// The map contour's levels and look, inside its card. The look is drawn on the client.
import { useId, useState } from "react";
import { CONTOUR_STYLE, type Contour, type ContourStyle } from "../shared/api";
import { validLevels } from "./explore";

// (v2's contour colours, viewer/layers.py OV_COLORS; the first is the map default)
export const CONTOUR_COLOURS = ["#f2f7ff", "#60a5fa", "#f472b6", "#facc15", "#4ade80", "#c084fc"];

/** A new contour's look: the first colour no contour uses yet (cycling when all are taken). */
export function nextContour(list: Contour[]): ContourStyle {
  const used = list.map(c => (c.style ?? CONTOUR_STYLE).color);
  return { ...CONTOUR_STYLE, color: CONTOUR_COLOURS.find(c => !used.includes(c)) ?? CONTOUR_COLOURS[list.length % CONTOUR_COLOURS.length] };
}

export function ContourLook({ levels, setLevels, style = CONTOUR_STYLE, setStyle }: {
  levels: string; setLevels: (levels: string) => void;
  style?: ContourStyle; setStyle: (style: ContourStyle) => void;
}) {
  const [bad, setBad] = useState(false), error = useId();
  const commit = (input: HTMLInputElement) => {
    const text = input.value.trim();
    if (!validLevels(text)) { setBad(true); return; }
    setBad(false);
    if (text !== levels) setLevels(text);
  };
  const set = (part: Partial<ContourStyle>) => setStyle({ ...style, ...part });
  return <div className="contour-look">
    <label>Levels
      <input key={levels} defaultValue={levels} placeholder="auto, 5, 15, 25 or -6:6:2" aria-invalid={bad}
        aria-describedby={bad ? error : undefined}
        onBlur={e => commit(e.currentTarget)} onKeyDown={e => e.key === "Enter" && commit(e.currentTarget)} /></label>
    {bad && <small id={error} role="alert">Use numbers separated by commas, start:stop:step or auto. The map keeps {levels || "auto"}.</small>}
    <div className="contour-colours" role="group" aria-label="Contour colour">
      {CONTOUR_COLOURS.map(c => <button key={c} aria-label={"Colour " + c} aria-pressed={style.color === c}
        style={{ background: c }} onClick={() => set({ color: c })} />)}
      <input type="color" aria-label="Custom contour colour" value={style.color} onChange={e => set({ color: e.target.value })} />
    </div>
    <label>Width (px)
      <input type="number" min={0.5} max={10} step={0.5} value={style.lw}
        onChange={e => e.target.valueAsNumber > 0 && e.target.valueAsNumber <= 10 && set({ lw: e.target.valueAsNumber })} /></label>
    <label><input type="checkbox" checked={style.neg_dashed} onChange={e => set({ neg_dashed: e.target.checked })} />Dash negative</label>
    <label><input type="checkbox" checked={style.clabel} onChange={e => set({ clabel: e.target.checked })} />Label the lines</label>
  </div>;
}
