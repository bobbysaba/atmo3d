import { useRef } from "react";
import { MIN_SHARE, place, resetAt, resize, type Bar as Divider, type LayoutNode } from "./layoutTree";

/** The dividers of a nested arrangement, drawn over flat sibling views (layoutTree.place).
 * Each is a keyboard separator (arrows ±5 %, Home or double-click resets its branch, Escape
 * leaves) that drags with the pointer. Keys stop here, so map shortcuts never see them. */
export function SplitBars({ tree, change, label }: {
  tree: LayoutNode; change: (tree: LayoutNode) => void; label: (id: string) => string;
}) {
  const names = (ids: string[]) => ids.map(label).join(", ");
  return <>{place(tree).bars.map(bar => <DividerBar key={bar.path.join(".") + ":" + bar.index} bar={bar}
    label={`Between ${names(bar.between[0])} and ${names(bar.between[1])}`}
    change={delta => change(resize(tree, bar.path, bar.index, delta))} reset={() => change(resetAt(tree, bar.path))} />)}</>;
}

/** done: a drag let go, or a key pressed (for what is costly to change at every move). */
export function DividerBar({ bar, label, change, reset, done }: { bar: Pick<Divider, "dir" | "at" | "from" | "to" | "size" | "span">;
  label: string; change: (delta: number) => void; reset: () => void; done?: () => void }) {
  const row = bar.dir === "row", axis = row ? "clientX" : "clientY";
  const start = useRef({ at: 0, px: 1, from: bar.size });
  const now = useRef(bar.size);
  now.current = bar.size;
  const style = row ? { left: `calc(${bar.at}% - 4px)`, top: bar.from + "%", height: bar.to - bar.from + "%", width: 8 }
    : { top: `calc(${bar.at}% - 4px)`, left: bar.from + "%", width: bar.to - bar.from + "%", height: 8 };
  return <div className="split-bar" data-dir={bar.dir} style={style} role="separator" tabIndex={0}
    aria-label={label + " · size"} aria-orientation={row ? "vertical" : "horizontal"}
    aria-valuemin={MIN_SHARE} aria-valuemax={100 - MIN_SHARE} aria-valuenow={Math.round(bar.size)}
    title="Drag or use arrow keys to resize · Double-click or Home to reset" onDoubleClick={reset}
    onPointerDown={e => {
      if (e.button !== 0 || !e.isPrimary) return;
      const box = e.currentTarget.offsetParent as HTMLElement | null;
      const extent = box ? (row ? box.clientWidth : box.clientHeight) : 1;
      start.current = { at: e[axis], px: Math.max(1, extent * bar.span / 100), from: bar.size };
      e.currentTarget.setPointerCapture(e.pointerId);
    }}
    onPointerMove={e => {
      if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
      const s = start.current; // (absolute from the press: clamping never drifts the drag)
      change(s.from + 100 * (e[axis] - s.at) / s.px - now.current);
    }}
    onLostPointerCapture={done}
    onKeyDown={e => {
      const back = row ? "ArrowLeft" : "ArrowUp", fwd = row ? "ArrowRight" : "ArrowDown";
      if (e.key === back) change(-5);
      else if (e.key === fwd) change(5);
      else if (e.key === "Home") reset();
      else if (e.key === "Escape") e.currentTarget.blur();
      else return;
      e.preventDefault(); e.stopPropagation();
      if (e.key === back || e.key === fwd) done?.();
    }} />;
}
