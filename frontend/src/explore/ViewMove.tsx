import type { Side } from "../shared/layoutTree";

// Rearranging views: drag a view's grip onto another view's edge (move beside it) or middle
// (swap places). The menu offers the same moves from the keyboard.
export type Drop = Side | "swap";
const TYPE = "application/x-atmo3d-view";
let dragging: string | undefined; // (dataTransfer data cannot be read during dragover)

/** Which part of a view the pointer is over: an edge within a quarter of the size, else the middle. */
export function dropZone(fx: number, fy: number): Drop {
  const edges: [Side, number][] = [["left", fx], ["right", 1 - fx], ["top", fy], ["bottom", 1 - fy]];
  const [side, d] = edges.reduce((a, b) => b[1] < a[1] ? b : a);
  return d < 0.25 ? side : "swap";
}

export function DragGrip({ id, name }: { id: string; name: string }) {
  return <span className="view-grip" draggable title={`Drag ${name} onto another view: an edge moves it there, the middle swaps`}
    aria-hidden="true"
    onDragStart={e => { dragging = id; e.dataTransfer.setData(TYPE, id); e.dataTransfer.effectAllowed = "move"; }}
    onDragEnd={() => { dragging = undefined; }}>⠿</span>;
}

/** Drop handlers for view `id`, and the hint to draw over it while a view hovers.
 * at/setAt: App's one hover state ({id, zone}), since panes are drawn in a loop.
 * The listeners are on the element itself: soundings, sections, plots and 3D are portals, whose
 * React events go to the component that made them and never reach the panel they are shown in. */
export type DropAt = { id: string; zone: Drop } | undefined;
export function dropTarget(id: string, enabled: boolean, at: DropAt, setAt: (d: DropAt) => void,
  apply: (from: string, drop: Drop) => void) {
  const zone = at && at.id === id ? at.zone : undefined; // (A and B of a comparison have no id)
  const ref = (el: HTMLElement | null) => {
    if (!el) return undefined;
    const under = (e: DragEvent) => {
      const r = el.getBoundingClientRect();
      return dropZone((e.clientX - r.left) / Math.max(1, r.width), (e.clientY - r.top) / Math.max(1, r.height));
    };
    const over = (e: DragEvent) => {
      if (!enabled || !e.dataTransfer?.types.includes(TYPE) || !dragging || dragging === id) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      const z = under(e);
      if (z !== zone) setAt({ id, zone: z });
    };
    const leave = (e: DragEvent) => {
      if (zone && !el.contains(e.relatedTarget as Node | null)) setAt(undefined);
    };
    const drop = (e: DragEvent) => {
      const from = dragging;
      setAt(undefined);
      if (!enabled || !from || from === id) return;
      e.preventDefault();
      dragging = undefined;
      apply(from, under(e));
    };
    el.addEventListener("dragover", over);
    el.addEventListener("dragleave", leave);
    el.addEventListener("drop", drop);
    return () => {
      el.removeEventListener("dragover", over);
      el.removeEventListener("dragleave", leave);
      el.removeEventListener("drop", drop);
    };
  };
  const hint = zone && <div className="drop-hint" data-zone={zone} aria-hidden="true">
    {zone === "swap" ? "Swap" : "Move here"}</div>;
  return { ref, hint };
}

const PLACES: [Drop, string][] = [["swap", "Swap places with"], ["left", "Move left of"], ["right", "Move right of"],
  ["top", "Move above"], ["bottom", "Move below"]];

/** Keyboard path for the same moves: value "<drop>:<other view id>". */
export function MoveMenu({ id, label, others, apply }: {
  id: string; label: string; others: [string, string][]; apply: (target: string, drop: Drop) => void;
}) {
  return <select className="pane-swap" aria-label={label} title="Swap or move this view" value=""
    onChange={e => { const [drop, ...rest] = e.target.value.split(":"); if (rest.length) apply(rest.join(":"), drop as Drop); }}>
    <option value="">⇄</option>
    {others.filter(([other]) => other !== id).map(([other, name]) => <optgroup key={other} label={name}>
      {PLACES.map(([drop, text]) => <option key={drop} value={drop + ":" + other}>{text} {name}</option>)}
    </optgroup>)}
  </select>;
}
