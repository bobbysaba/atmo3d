import { useRef, useState } from "react";
import type { Bounds, Layer } from "../shared/api";
import { midValue } from "../shared/map";
import { Limit } from "../shared/Scale";

type Scale = Pick<Layer, "palette" | "lo" | "hi" | "log">;
/** Whether two fills draw with the same colourbar. */
export const sameScale = (a?: Layer, b?: Layer) => !!a && !!b && a.units === b.units && a.lo === b.lo &&
  a.hi === b.hi && a.log === b.log && a.palette?.join() === b.palette?.join();
const clamp = (n: number) => Math.max(0, Math.min(1, n));

/** edit: apply new limits; start: a limit was clicked (playback stops so the range holds still). */
export function Legend({ scale, units, edit, start, docked=false, beside=false }: { docked?:boolean; beside?:boolean; // (beside: next to its plot, not on it)
  scale?: Scale; units?: string; edit?: (bounds: Bounds) => void; start?: () => void }) {
  const [typing, type] = useState<0 | 1>();
  const [position, move] = useState([1, 1]);
  const grab = useRef([0, 0]);
  if (!scale?.palette?.length || scale.lo == null || scale.hi == null) return null;
  const { lo, hi, palette } = scale;
  const [x, y] = position.map(v => 100 * v + "%");
  return <div className={docked?"legend docked"+(beside?" beside":""):"legend"} role="group" aria-label={"Color scale " + units}
    title={beside?undefined:docked?"Change colourbar position in the inspector, under All maps":"Drag to move · arrow keys to move · Home to reset"}
    tabIndex={docked?undefined:0} style={docked?undefined:{ left:position[0]===1 && position[1]===1 ? "var(--legend-left,100%)" : x, top:y, transform:"translate(-" + x + ", -" + y + ")" }}
    onKeyDown={e => {
      e.stopPropagation();
      if(docked || (e.target as Element).closest("input")) return;
      if (e.key === "Home") move([1, 1]);
      if (!e.key.startsWith("Arrow")) return;
      e.preventDefault();
      move(([a,b]) => [clamp(a + (e.key === "ArrowRight" ? .1 : e.key === "ArrowLeft" ? -.1 : 0)),
        clamp(b + (e.key === "ArrowDown" ? .1 : e.key === "ArrowUp" ? -.1 : 0))]);
    }}
    onPointerDown={e => {
      e.stopPropagation();
      if(docked) return;
      if ((e.target as Element).closest("button,input")) return;
      const el = e.currentTarget, r = el.getBoundingClientRect();
      grab.current = [e.clientX - r.left, e.clientY - r.top];
      el.setPointerCapture(e.pointerId);
    }}
    onPointerMove={e => {
      e.stopPropagation();
      if(docked) return;
      const el = e.currentTarget;
      if (!el.hasPointerCapture(e.pointerId)) return;
      const r = el.parentElement!.getBoundingClientRect();
      move([clamp((e.clientX - r.left - grab.current[0]) / Math.max(1, r.width - el.offsetWidth)),
        clamp((e.clientY - r.top - grab.current[1]) / Math.max(1, r.height - el.offsetHeight))]);
    }}>
    <div className="ramp" style={{ backgroundImage: (docked?"linear-gradient(to top,":"linear-gradient(to right,") +
      palette.map((c,i) => c + " " + i*100/palette.length + "% " + (i+1)*100/palette.length + "%").join(",") + ")" }} />
    <div className="ticks">{[lo, midValue(lo, hi, scale.log), hi].map((n,i) => edit && i !== 1 ?
      typing === i/2 ? <Limit key={i} autoFocus bounds={[lo,hi]} end={typing} label={i ? "Upper limit" : "Lower limit"} apply={edit} close={() => type(undefined)} /> :
      <button key={i} onClick={() => { start?.(); type(i ? 1 : 0); }} title={"Click to type the " + (i ? "upper" : "lower") + " limit"}>{+n.toPrecision(4)}</button> : <span key={i}>{+n.toPrecision(4)}</span>)}</div><b>{units}</b>
  </div>;
}
