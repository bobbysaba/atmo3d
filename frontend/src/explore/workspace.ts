import { panelTime, windList, type Contour, type MapQuery, type Panel } from "../shared/api";
import { validWindow, type PlotWindow } from "./plotZoom";
import { fromGrid, isLeaf, leaves, move as moveLeaf, remove as removeLeaf, split as splitLeaf, swap as swapLeaves, validTree, type LayoutNode, type Side } from "../shared/layoutTree";

// Layout only: panel identities, arrangement and sizes. Science stays in MapQuery.
export type Layout = { dir: "row" | "column"; col: number; row: number };
// Views beside the maps. Each shows the one existing tool of that kind, moved into a
// tile (the section, the soundings, the regional plots, the 3D scene), so it holds no science
// itself. The 3D view follows the query's scene flag (App keeps the two in step).
export const TILE_KINDS = ["section", "sounding", "series", "scene"] as const;
export type TileKind = typeof TILE_KINDS[number];
export type Tile = { id: string; kind: TileKind };
// `ids` follow the science index (0 = primary); `order` is the map and tile ids in screen order.
// `tree`: a nested arrangement (layoutTree.ts) of the ids; without one, the grid of dir/col/row.
export type Workspace = Layout & { ids: string[]; tiles: Tile[]; order: string[]; next: number; selected: string; full?: string; tree?: LayoutNode };
// Saved form: `order[slot]` is a map index or a tile kind. Older files have no order.
// `tree` leaves are "map:<index>" or a tile kind. Older files have no tree.
export type SavedLayout = Layout & { order?: (number | TileKind)[]; tree?: LayoutNode };

/** The arrangement in use: the nested tree when it holds exactly these views, else the grid. */
export function arrangement(w: Workspace): LayoutNode {
  return w.tree && validTree(w.tree, w.order) ? w.tree : fromGrid(w.order, w.dir, w.col, w.row);
}
function relabel(n: LayoutNode, f: (id: string) => string): LayoutNode {
  return isLeaf(n) ? { id: f(n.id) } : { ...n, children: n.children.map(c => relabel(c, f)) };
}

export const defaultLayout: Layout = { dir: "row", col: 50, row: 50 };
export const MAX_PANELS = 4;

export function workspace(count: number): Workspace {
  return fit({ ...defaultLayout, ids: [], tiles: [], order: [], next: 0, selected: "" }, count);
}

// Keep identities when the panel count changes elsewhere (Layout, Load Explore, Refresh).
export function fit(w: Workspace, count: number): Workspace {
  const ids = w.ids.slice(0, count);
  let next = w.next;
  while (ids.length < count) ids.push("p" + next++);
  const tiles = (w.tiles ?? []).slice(0, Math.max(0, MAX_PANELS - count)); // (maps take priority)
  const all = [...ids, ...tiles.map(t => t.id)];
  const order = [...w.order.filter(id => all.includes(id)), ...all.filter(id => !w.order.includes(id))];
  return { ...w, ids, tiles, order, next, selected: ids.includes(w.selected) ? w.selected : ids[0],
    full: w.full && all.includes(w.full) ? w.full : undefined,
    tree: w.tree && validTree(w.tree, order) ? w.tree : undefined };
}

export const total = (w: Workspace) => w.ids.length + w.tiles.length;
export const tileOf = (w: Workspace, kind: TileKind) => w.tiles.find(t => t.kind === kind);

// A maximized section still draws its owner's map in the locator.
export function needsView(w:Workspace,id:string|undefined,locator?:string) {
  return !!id && (!w.full || w.full===id || (id===locator && w.full===tileOf(w,"section")?.id));
}

// One tile per kind, placed after the selected panel (on its right, or below it).
export function addTile(w: Workspace, kind: TileKind, side: "right" | "bottom" = "right"): Workspace {
  if (total(w) >= MAX_PANELS || tileOf(w, kind)) return w;
  const id = "t" + w.next, order = [...w.order];
  order.splice(order.indexOf(w.selected) + 1, 0, id);
  return { ...w, tiles: [...w.tiles, { id, kind }], order, next: w.next + 1, full: undefined,
    tree: splitLeaf(arrangement(w), w.selected, id, side) };
}

export function removeTile(w: Workspace, id: string): Workspace {
  return { ...w, tiles: w.tiles.filter(t => t.id !== id), order: w.order.filter(o => o !== id),
    full: w.full === id ? undefined : w.full, tree: removeLeaf(arrangement(w), id) ?? undefined };
}

// Linked panels after the primary map, which keeps fill, contour, overlays and winds.
export function panels(q: MapQuery): Panel[] {
  return q.mode === "linked" ? [q.second ?? { field: q.contour, k: q.ck }, ...q.extra ?? []] : [];
}

export function sectionOutput(q:MapQuery,index:number,nt:number) {
  if(!index) return q.t;
  const item=panels(q)[index-1];
  if(item && !item.folder) return panelTime(item,q.t,nt);
}

export function refreshedHold(hold:number|undefined,old:number[],times:number[]) {
  if(hold===undefined) return;
  const time=old[hold];
  return times.reduce((best,t,i)=>Math.abs(t-time)<Math.abs(times[best]-time)?i:best,0);
}

export function promotionError(q:MapQuery,nt:number) {
  const [next,...others]=panels(q);
  if(!next || next.folder) return "Choose the open run on Map 2 before closing Map 1.";
  const t=panelTime(next,q.t,nt);
  if(t===undefined) return "Choose a time with an output on Map 2 first.";
  if(others.some(p=>p.hold===undefined && Math.abs((p.dt??0)+q.t-t)>=nt))
    return "Reduce the time offsets before closing Map 1. A linked map would have no reachable outputs.";
}

export function panelQuery(q:MapQuery,index:number):MapQuery {
  const item=panels(q)[index-1];
  if(!item) return q;
  return {...q,fill:item.field,fk:item.k,bounds:item.bounds,cmap:item.cmap,log:item.log,
    contour:"",ck:item.k,contourStyle:undefined,contours:undefined,analysis:undefined,overlays:undefined,bands:undefined,wind:item.layers?item.layers.wind:q.wind,winds:item.layers?item.layers.winds:q.winds,...item.layers};
}

export function updatePanel(q:MapQuery,index:number,next:MapQuery):MapQuery {
  if(!index) return next;
  const list=panels(q);
  const {fill,fk,bounds,cmap,log,contour,ck,levels,contourStyle,contours,analysis,overlays,wind,winds,bands}=next;
  list[index-1]={...list[index-1],field:fill,k:fk,bounds,cmap,log,layers:{contour,ck,levels,contourStyle,contours,analysis,overlays,wind,winds,bands}};
  return withPanels(q,list);
}

export function timeLink(item:Panel, mode:string, displayed:number|undefined):Panel {
  return {...item,dt:mode==="offset"?item.dt??-1:undefined,
    timeGroup:mode==="B"?"B":undefined,
    hold:mode==="hold" || mode==="B"?displayed:undefined};
}

/** Joining a secondary group adopts its value. Editing a member updates its peers. */
export function changeLinks(q:MapQuery,index:number,item:Panel):MapQuery {
  const list=panels(q), before=list[index-1];
  if(!before) return q;
  const time=item.timeGroup && !before.timeGroup ? list.find(p=>p.timeGroup)?.hold : undefined;
  const view=item.extentGroup && !before.extentGroup ? list.find(p=>p.extentGroup)?.view : undefined;
  const next={...item,hold:time??item.hold,view:view??item.view};
  return withPanels(q,list.map((p,i)=>{
    if(i===index-1) return next;
    if(next.timeGroup && p.timeGroup) p={...p,hold:next.hold};
    if(next.extentGroup && p.extentGroup) p={...p,view:next.view};
    return p;
  }));
}

function withPanels(q: MapQuery, list: Panel[]): MapQuery {
  return { ...q, mode: list.length ? "linked" : "map", second: list[0],
    extra: list.length > 1 ? list.slice(1) : undefined, primaryStorm: list.length ? q.primaryStorm : undefined };
}

function primaryPanel(q:MapQuery):Panel {
  return { field: q.fill, k: q.fk, bounds: q.bounds, cmap: q.cmap, log: q.log, storm: q.primaryStorm,
    layers:{contour:q.contour,ck:q.ck,levels:q.levels,contourStyle:q.contourStyle,contours:q.contours,wind:q.wind,winds:q.winds,analysis:q.analysis,overlays:q.overlays,bands:q.bands} };
}

// Keep screen positions and output times while changing which map drives the workspace.
export function makeLeader(q:MapQuery,w:Workspace,index:number,nt:number) {
  const list=panels(q), leader=list[index-1];
  if(!leader) return "Select a linked map.";
  if(leader.folder) return "Choose the open run on this map before making it the leader.";
  const t=panelTime(leader,q.t,nt);
  if(t===undefined) return "Choose a time with an output on this map first.";
  const primary=panelQuery(q,index);
  list[index-1]=primaryPanel(q);
  const shifted=list.map(item=>{
    if(item.hold!==undefined) return item;
    const dt=(item.dt??0)+q.t-t;
    return {...item,dt:dt||undefined};
  });
  if(shifted.some(item=>Math.abs(item.dt??0)>=nt))
    return "Reduce the time offsets first. A linked map would have no reachable outputs.";
  const ids=[...w.ids];
  [ids[0],ids[index]]=[ids[index],ids[0]];
  const panel=q.relative?.panel;
  const relative=q.relative && {...q.relative,panel:panel===index?0:panel===0?index:q.relative.panel};
  return {q:withPanels({...primary,t,relative,primaryStorm:leader.storm,view:leader.view??q.view},shifted),
    w:{...w,ids,selected:ids[0]}};
}

// A copy of panel `index` (0 = primary) placed right after it.
export function splitPanel(q: MapQuery, index: number): MapQuery {
  const list = panels(q);
  if (list.length + 1 + Number(!!q.scene) >= MAX_PANELS) return q;
  const copy = index ? { ...list[index - 1] } : primaryPanel(q);
  list.splice(index, 0, copy);
  const relative = q.relative && { ...q.relative, panel: q.relative.panel > index ? q.relative.panel + 1 : q.relative.panel };
  return { ...withPanels(q, list), relative };
}

// Closing the primary promotes the next map with its own fill, level, scale and storm.
export function closePanel(q: MapQuery, index: number): MapQuery {
  const list = panels(q);
  if (!list.length) return q;
  const relative = !q.relative || q.relative.panel === index ? undefined
    : { ...q.relative, panel: q.relative.panel - Number(q.relative.panel > index) };
  if (index) return { ...withPanels(q, list.filter((_, i) => i !== index - 1)), relative };
  const [next, ...rest] = list;
  const t=next.hold??q.t+(next.dt??0);
  const shifted=rest.map(p=>p.hold!==undefined?p:{...p,dt:((p.dt??0)+q.t-t)||undefined});
  return { ...withPanels({ ...q, primaryStorm: next.storm, view: next.view ?? q.view }, shifted), t, fill: next.field, fk: next.k,
    bounds: next.bounds, cmap: next.cmap, log: next.log, analysis: undefined, overlays: undefined,
    contour: "", contourStyle: undefined, contours: undefined, bands: undefined, wind:next.layers ? next.layers.wind : q.wind, winds:next.layers ? next.layers.winds : q.winds, ...next.layers, relative };
}

export function insertId(w: Workspace, index: number, dir: Layout["dir"]): Workspace {
  const id = "p" + w.next, ids = [...w.ids];
  ids.splice(index + 1, 0, id);
  const order = [...w.order];
  order.splice(order.indexOf(w.ids[index]) + 1, 0, id);
  return { ...w, ids, order, next: w.next + 1, selected: id, full: undefined, dir: total(w) === 1 ? dir : w.dir,
    tree: splitLeaf(arrangement(w), w.ids[index], id, dir === "row" ? "right" : "bottom") };
}

export function removeId(w: Workspace, index: number): Workspace {
  // (tiles keep their places)
  const gone = w.ids[index];
  return fit({ ...w, ids: w.ids.filter(id => id !== gone), order: w.order.filter(id => id !== gone), full: undefined,
    tree: removeLeaf(arrangement(w), gone) ?? undefined }, w.ids.length - 1);
}

// Screen slot of panel `index`.
export function slot(w: Workspace, index: number) {
  return w.order.indexOf(w.ids[index]);
}

// Exchange screen places only; what each map shows stays with its id.
export function swap(w: Workspace, a: string, b: string): Workspace {
  return { ...w, order: w.order.map(id => id === a ? b : id === b ? a : id), tree: w.tree && swapLeaves(w.tree, a, b) };
}

// Re-split: id goes beside target; screen order follows the new tree.
export function moveView(w: Workspace, id: string, target: string, side: Side): Workspace {
  const tree = moveLeaf(arrangement(w), id, target, side);
  return { ...w, tree, order: leaves(tree) };
}

export function where(w: Layout, count: number, s: number) {
  if (count === 2) return w.dir === "row" ? ["left", "right"][s] : ["top", "bottom"][s];
  return (count === 3 ? ["top left", "top right", "bottom"] : ["top left", "top right", "bottom left", "bottom right"])[s];
}

export function saveLayout(w: Workspace): SavedLayout {
  const kind = (id: string) => w.tiles.find(t => t.id === id)!.kind;
  const token = (id: string) => w.ids.includes(id) ? "map:" + w.ids.indexOf(id) : kind(id);
  const tree = w.tree && validTree(w.tree, w.order) ? relabel(w.tree, token) : undefined;
  return { dir: w.dir, col: w.col, row: w.row, order: w.order.map(id => w.ids.includes(id) ? w.ids.indexOf(id) : kind(id)),
    ...tree ? { tree } : {} };
}

// Apply a validated saved layout to a workspace already fitted to its panel count.
export function loadLayout(w: Workspace, l: SavedLayout): Workspace {
  let next = w.next;
  const tiles: Tile[] = (l.order ?? []).flatMap(o => typeof o === "string" ? [{ id: "t" + next++, kind: o }] : []);
  const order = l.order ? l.order.map(o => typeof o === "string" ? tiles.find(t => t.kind === o)!.id : w.ids[o]) : [...w.ids];
  const id = (token: string) => token.startsWith("map:") ? w.ids[Number(token.slice(4))] : tiles.find(t => t.kind === token)?.id ?? token;
  const tree = l.tree ? relabel(l.tree, id) : undefined;
  return { ...w, dir: l.dir, col: l.col, row: l.row, full: undefined, tiles, order, next,
    tree: tree && validTree(tree, order) ? tree : undefined };
}

// zoom: the visible part of every section, by fractions of its length and height
export type SectionView={position:string;previous:string;size:number;zoom?:PlotWindow};
export const defaultSectionView:SectionView={position:"dock",previous:"dock",size:35};

/** Session focus uses map indices and screen slots because tile IDs change on reload. */
export function sessionFocus(w:Workspace,sectionOwner:string,sectionView=defaultSectionView) {
  return {sectionView,selected:w.ids.indexOf(w.selected),section:Math.max(0,w.ids.indexOf(sectionOwner)),
    full:w.full?w.order.indexOf(w.full):undefined};
}

export function restoreFocus(w:Workspace,focus?:ReturnType<typeof sessionFocus>) {
  const {selected=0,section=0,full,sectionView=defaultSectionView}=focus??{};
  const positions=["dock","pin","float"];
  if(!sectionView || !positions.includes(sectionView.previous) ||
    ![...positions,"maximize"].includes(sectionView.position) || !Number.isFinite(sectionView.size) ||
    sectionView.size<20 || sectionView.size>80 || (sectionView.zoom && !validWindow(sectionView.zoom))) throw Error("Invalid saved section position.");
  if(![selected,section].every(i=>Number.isInteger(i) && w.ids[i]) ||
     (full!==undefined && (!Number.isInteger(full) || !w.order[full])))
    throw Error("Invalid saved map or maximized view.");
  return {sectionView,workspace:{...w,selected:w.ids[selected],full:full===undefined?undefined:w.order[full]},sectionOwner:w.ids[section]};
}

export function resetWorkspace(w: Workspace): Workspace {
  return { ...w, ...defaultLayout, order: [...w.ids, ...w.tiles.map(t => t.id)], full: undefined, tree: undefined };
}

// Grid tracks; a divider occupies the middle track.
export function tracks(w: Layout, count: number) {
  const split = (share: number) => `minmax(0,${100 - share}fr) 8px minmax(0,${share}fr)`;
  return {
    gridTemplateColumns: count > 2 || (count === 2 && w.dir === "row") ? split(w.col) : "minmax(0,1fr)",
    gridTemplateRows: count > 2 || (count === 2 && w.dir === "column") ? split(w.row) : "minmax(0,1fr)",
  };
}

// Grid cell of panel `i`; with three, the last spans the lower row.
export function cell(w: Layout, count: number, i: number) {
  if (count === 2) return w.dir === "row" ? { gridColumn: 1 + 2 * i, gridRow: 1 } : { gridColumn: 1, gridRow: 1 + 2 * i };
  if (count > 2) return { gridColumn: count === 3 && i === 2 ? "1 / -1" : 1 + 2 * (i % 2), gridRow: 1 + 2 * Math.floor(i / 2) };
  return { gridColumn: 1, gridRow: 1 };
}

export function validLayout(l: unknown, count: number): l is SavedLayout {
  const v = l as SavedLayout, share = (n: number) => Number.isFinite(n) && n >= 20 && n <= 80;
  const order = v?.order;
  if (order !== undefined && !Array.isArray(order)) return false;
  const maps = order?.filter(i => typeof i !== "string") ?? [];
  const tokens = order?.map(o => typeof o === "string" ? o : "map:" + o) ?? [];
  return !!v && (v.dir === "row" || v.dir === "column") && share(v.col) && share(v.row) &&
    (v.tree === undefined || (order !== undefined && validTree(v.tree, tokens))) &&
    (order === undefined || (order.length <= MAX_PANELS && maps.length === count &&
      new Set(order).size === order.length &&
      order.every(i => (TILE_KINDS as readonly unknown[]).includes(i) || (Number.isInteger(i) && (i as number) >= 0 && (i as number) < count))));
}

/** A map's contours in order: the first (contour, ck, levels, contourStyle), then the rest. */
export function contourList(q: Pick<MapQuery, "contour" | "ck" | "levels" | "contourStyle" | "contours">): Contour[] {
  return q.contour ? [{ field: q.contour, k: q.ck, levels: q.levels, style: q.contourStyle }, ...q.contours ?? []] : [];
}

/** q with these contours; none leaves contour off and keeps its level and levels for the next one. */
export function withContours<Q extends MapQuery>(q: Q, list: Contour[]): Q {
  const [first, ...rest] = list;
  return { ...q, contour: first?.field ?? "", ck: first?.k ?? q.ck, levels: first?.levels ?? q.levels,
    contourStyle: first?.style, contours: rest.length ? rest : undefined };
}

/** Nothing but the map window differs: the section, the 3D view and fixed maps stay as drawn. */
export function viewOnly(a: MapQuery, b: MapQuery) {
  return (Object.keys({ ...a, ...b }) as (keyof MapQuery)[]).every(k => k === "view" || a[k] === b[k]);
}

const without = (q: MapQuery, ...keys: string[]) => JSON.stringify(q, (k, v) => keys.includes(k) ? undefined : v);
/** a and b differ only in fixed colour ranges (map.ts recolour may draw them without a request). */
export const rangeOnly = (a: MapQuery, b: MapQuery) => a.t === b.t && !b.comparison?.triptych &&
  without(a) !== without(b) && without(a, "bounds") === without(b, "bounds");
/** a and b show the same thing at two outputs (following a storm moves the window too). */
export const stepOnly = (a: MapQuery, b: MapQuery) =>
  without(a, "t", "motion", "view", "box") === without(b, "t", "motion", "view", "box");

/** a and b differ only in contour looks, wind references or fill bands (drawn on the client): no new map request. */
export function contourStyleOnly(a: MapQuery, b: MapQuery) {
  const styles = (q?: Pick<MapQuery, "contourStyle" | "contours" | "wind" | "winds">) => [windList(q ?? {}).map(w => [w.ref, w.color, w.density]), q?.contourStyle, ...q?.contours?.map(c => c.style) ?? []];
  const looks = (q: MapQuery) => JSON.stringify([styles(q), q.bands, ...panels(q).map(p => [styles(p.layers), p.layers?.bands])]);
  if (a === b || looks(a) === looks(b)) return false;
  const same = (x: object | undefined, y: object | undefined, skip: string, inner?: (k: string) => boolean): boolean => {
    if (!x || !y) return x === y;
    const p = x as Record<string, unknown>, r = y as Record<string, unknown>;
    return Object.keys({ ...p, ...r }).every(k => k === skip || k === "bands" || p[k] === r[k] || !!inner?.(k));
  };
  const winds = (x?: MapQuery["wind"], y?: MapQuery["wind"]) => same(x, y, "ref", k => k === "color" || k === "density");
  const more = (x?: MapQuery["winds"], y?: MapQuery["winds"]) => x?.length === y?.length && !!x?.every((w, i) => winds(w, y![i]));
  const lines = (x?: Contour[], y?: Contour[]) => x?.length === y?.length && !!x?.every((c, i) => same(c, y![i], "style"));
  const layers = (x?: Panel["layers"], y?: Panel["layers"]) => same(x, y, "contourStyle", k => k === "wind" ? winds(x!.wind,y!.wind) : k === "winds" ? more(x!.winds,y!.winds) : k === "contours" && lines(x!.contours, y!.contours));
  const panel = (x?: Panel, y?: Panel) => same(x, y, "", k => k === "layers" && layers(x!.layers, y!.layers));
  return same(a, b, "contourStyle", k => k === "wind" ? winds(a.wind,b.wind) : k === "winds" ? more(a.winds,b.winds) : k === "contours" ? lines(a.contours, b.contours) : k === "second" ? panel(a.second, b.second) :
    k === "extra" && a.extra?.length === b.extra?.length && !!a.extra?.every((p, i) => panel(p, b.extra![i])));
}

/** Map `index`'s fill (0 primary, 1-3 linked maps, 4+ map 1's overlays) replaced by `item`.
 * In A | B | change, maps 1-2 share A and B's fill and map 3 is the change. */
export function changePanel(q: MapQuery, index: number, item: Panel): MapQuery {
  if (index >= 4) return { ...q, overlays:q.overlays?.map((o,i)=>i===index-4?{...o,...item}:o) };
  if(q.comparison?.triptych && index<=2) {
    if(index===2) return {...q,bounds:item.bounds,cmap:item.cmap,log:item.log};
    return {...q,fill:item.field,bounds:item.field===q.fill?q.bounds:undefined,
      comparison:{...q.comparison,shared:item.bounds,colors:item.cmap}};
  }
  if (!index) return { ...q,
    comparison:q.comparison && item.field!==q.fill?{...q.comparison,shared:undefined,colors:undefined}:q.comparison,
    analysis:item.field===q.fill?q.analysis:undefined, cmap:item.cmap, log:item.log, fill: item.field, fk: item.k, bounds: item.bounds };
  if (index === 1) return { ...q, second: item };
  return { ...q, extra: q.extra?.map((p,i) => i === index - 2 ? item : p) };
}

/** Give view `id` another kind in its own place. A new map copies the selected map. The last
 * map stays a map (it holds the time, window and tools), and there is one view per other kind. */
export function changeView(q: MapQuery, w: Workspace, id: string, kind: TileKind | "map"): { q: MapQuery; w: Workspace } {
  const index = w.ids.indexOf(id), isMap = index >= 0;
  if (kind === "map" ? isMap : !!tileOf(w, kind) || (isMap && w.ids.length === 1)) return { q, w };
  const fresh = (kind === "map" ? "p" : "t") + w.next, place = (o: string) => o === id ? fresh : o;
  const ids = w.ids.filter(o => o !== id), tiles = w.tiles.filter(t => t.id !== id);
  if (isMap) q = closePanel(q, index);
  if (kind !== "scene" && w.tiles.some(t => t.id === id && t.kind === "scene")) q = { ...q, scene: undefined, sceneBox: undefined };
  if (kind === "scene") q = { ...q, scene: true, sceneBox: undefined };
  if (kind === "map") {
    const source = Math.max(0, w.ids.indexOf(w.selected));
    q = splitPanel(q, source);
    ids.splice(source + 1, 0, fresh);
  } else tiles.push({ id: fresh, kind });
  return { q, w: { ...w, ids, tiles, order: w.order.map(place), next: w.next + 1, full: w.full && place(w.full),
    selected: kind === "map" ? fresh : w.selected === id ? ids[0] : w.selected, tree: relabel(arrangement(w), place) } };
}

// Layout menu: a number of panels and their arrangement. Open views keep their place in order
// (the selected map first to stay, then map 1, then the rest); new panels copy the selected map.
export const PRESETS = { one: "One panel", row: "Two side by side", column: "Two stacked", four: "Four panels" } as const;
export type Preset = keyof typeof PRESETS;
export function layoutPreset(q: MapQuery, w: Workspace, preset: Preset): { q: MapQuery; w: Workspace } {
  const count = preset === "one" ? 1 : preset === "four" ? 4 : 2, selected = w.selected;
  const keep = [...new Set([selected, w.ids[0], ...w.order])].slice(0, count);
  for (let i = w.ids.length - 1; i >= 0; i--) if (!keep.includes(w.ids[i])) { q = closePanel(q, i); w = removeId(w, i); }
  for (const tile of w.tiles) if (!keep.includes(tile.id)) w = removeTile(w, tile.id);
  if (q.scene && !tileOf(w,"scene")) q = {...q,scene:undefined,sceneBox:undefined};
  while (total(w) < count) {
    const index = w.ids.indexOf(selected);
    q = splitPanel(q, index); w = { ...insertId(w, index, "row"), selected };
  }
  return { q, w: { ...w, ...defaultLayout, dir: preset === "column" ? "column" : "row", selected, full: undefined, tree: undefined } };
}

/** The preset the arrangement matches, or "" for one made by hand. */
export function presetOf(w: Workspace): Preset | "" {
  const tree = arrangement(w), n = total(w);
  return n === 1 ? "one" : n === 4 ? "four" : n === 2 && "dir" in tree ? tree.dir : "";
}
