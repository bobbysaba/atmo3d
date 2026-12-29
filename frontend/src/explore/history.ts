// Undo and redo for Explore. A moment is everything a step puts back; useUndo records one whenever
// the workspace has been still for a short while, so a drag or a slider makes a single step.
import type { Camera } from "./explore";
import type { MapQuery } from "../shared/api";
import type { SectionView, Workspace } from "./workspace";

export type Moment = { q: MapQuery; ws: Workspace; camera?: Camera; sectionView?: SectionView; soundingOptions?: { limits: object } };
/** last: the kind of step that led here, if it was just recorded. */
export type Trail<M extends Moment> = { past: M[]; present: M; future: M[]; last?: string };
const LIMIT = 100;

// (a camera read back from the 3D view differs from the one put there by rounding)
const sameCamera = (a?: Camera, b?: Camera) => a === b || (!!a && !!b && [a.position, a.target].flat()
  .every((v, i) => Math.abs(v - [b.position, b.target].flat()[i]) < 1e-3));

/** The names of what differs: query keys, "layout", "selected" (the map being edited) and the moment's own keys.
 * `window` and `framing` are left out: they only accompany the query's view. */
export function changes<M extends Moment>(a: M, b: M): string[] {
  const flat = ({ q, ws: { selected, ...layout }, camera, sectionView, soundingOptions, ...rest }: M): Record<string, unknown> => ({ ...q, ...rest, selected, layout,
    sectionZoom: sectionView?.zoom, sectionView: { ...sectionView, zoom: undefined },
    soundingZoom: soundingOptions?.limits, soundingOptions: { ...soundingOptions, limits: undefined }, window: undefined, framing: undefined });
  const x = flat(a), y = flat(b);
  return [...Object.keys({ ...x, ...y }).filter(k => x[k] !== y[k] && JSON.stringify(x[k]) !== JSON.stringify(y[k])),
    ...sameCamera(a.camera, b.camera) ? [] : ["camera"]];
}

const GROUPS: [string, string[]][] = [
  ["time step", ["t"]],
  ["view change", ["view", "camera", "sectionZoom", "soundingZoom"]],
  ["layout change", ["layout", "mode", "scene", "sceneBox", "sectionView", "sectionOwner", "dockedLegends", "separateLegends"]],
  ["selection", ["line", "cuts", "section", "relative", "parcels", "parcelIds", "parcelField", "streamSelection",
    "anchors", "soundings", "soundingOptions", "region", "regionGroup", "labels"]],
];
/** What a step did, for its button: the broadest group it touches, else a layer change. */
function kind(keys: string[]) {
  const groups = GROUPS.filter(([, names]) => keys.some(k => names.includes(k)));
  return groups.length && (groups.some(([name]) => name === "layout change" || name === "selection") ||
    keys.every(k => groups.some(([, names]) => names.includes(k)))) ? groups.at(-1)![0] : "layer change";
}

/** The trail with `next` as its present. Choosing which map to edit is no step of its own,
 * and steps through time in a row make one. */
export function record<M extends Moment>(trail: Trail<M> | undefined, next: M): Trail<M> {
  if (!trail) return { past: [], present: next, future: [] };
  const keys = changes(trail.present, next);
  if (!keys.length) return trail;
  if (keys.every(k => k === "selected")) return { ...trail, present: next };
  const last = kind(keys);
  if (last === "time step" && trail.last === last) return { ...trail, present: next, future: [] };
  return { past: [...trail.past, trail.present].slice(-LIMIT), present: next, future: [], last };
}

export function undo<M extends Moment>({ past, present, future }: Trail<M>): Trail<M> | undefined {
  return past.length ? { past: past.slice(0, -1), present: past.at(-1)!, future: [present, ...future] } : undefined;
}

export function redo<M extends Moment>({ past, present, future }: Trail<M>): Trail<M> | undefined {
  return future.length ? { past: [...past, present], present: future[0], future: future.slice(1) } : undefined;
}

/** What the Undo and Redo buttons would put back. */
export const steps = <M extends Moment>(trail?: Trail<M>) => ({
  undo: trail?.past.length ? kind(changes(trail.past.at(-1)!, trail.present)) : undefined,
  redo: trail?.future.length ? kind(changes(trail.present, trail.future[0])) : undefined,
});
