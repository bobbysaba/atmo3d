import { expect, it } from "vitest";
import type { MapQuery } from "../shared/api";
import { needsView, sectionOutput, refreshedHold, promotionError, timeLink, changeLinks, makeLeader, panelQuery, updatePanel, addTile, arrangement, cell, closePanel, fit, insertId, loadLayout, panels, removeId, removeTile, resetWorkspace, saveLayout, slot, splitPanel, swap, tileOf, total, tracks, validLayout, where, workspace, MAX_PANELS, layoutPreset, changeView, presetOf, contourStyleOnly } from "./workspace";
import { leaves, place as placeViews } from "../shared/layoutTree";

const one: MapQuery = { mode: "map", t: 3, fill: "dbz", fk: 2, contour: "w", ck: 5, levels: "5", maxpix: 900,
  bounds: [0, 60], cmap: "radar", view: [0, 10, 0, 10], line: [0, 0, 5, 5], overlays: [{ field: "th", k: 0, opacity: 1, hidden: false }] };

it("splits a single map into a copy of its fill, keeping time, extent and layers", () => {
  const two = splitPanel(one, 0);
  expect(two).toMatchObject({ mode: "linked", t: 3, view: [0, 10, 0, 10], contour: "w", overlays: one.overlays, line: one.line });
  expect(panels(two)).toEqual([{ field: "dbz", k: 2, bounds: [0, 60], cmap: "radar", storm: undefined, layers:{contour:"w",ck:5,levels:"5",overlays:one.overlays} }]);
});

it("changes one panel without touching the other and stops at four", () => {
  const two = splitPanel(one, 0), three = splitPanel({ ...two, second: { field: "w", k: 1 } }, 1);
  expect(panels(three)).toEqual([{ field: "w", k: 1 }, { field: "w", k: 1 }]);
  expect(three).toMatchObject({ fill: "dbz", fk: 2 });
  const four = splitPanel(three, 0);
  expect(panels(four)).toHaveLength(3);
  expect(splitPanel(four, 0)).toBe(four);
});

it("closes a linked map or promotes the next map when the primary closes", () => {
  const three = { ...splitPanel(splitPanel(one, 0), 1), relative: { panel: 2, origin: [0, 0] as [number, number] } };
  const two = closePanel(three, 1);
  expect(panels(two)).toHaveLength(1);
  expect(two.relative?.panel).toBe(1);
  expect(closePanel(two, 1)).toMatchObject({ mode: "map", second: undefined, extra: undefined, t: 3, view: one.view, overlays: one.overlays });
  const promoted = closePanel({ ...two, second: { field: "w", k: 4, storm: 1 } }, 0);
  expect(promoted).toMatchObject({ mode: "map", fill: "w", fk: 4, contour: "", overlays: undefined, line: one.line, t: 3, view: one.view });
});

it("keeps panel identities stable as panels open, close and change elsewhere", () => {
  let w = insertId(workspace(1), 0, "column");
  expect(w).toMatchObject({ ids: ["p0", "p1"], selected: "p1", dir: "column" });
  w = insertId(w, 0, "row");
  expect(w.ids).toEqual(["p0", "p2", "p1"]);
  expect(w.dir).toBe("column");
  w = removeId({ ...w, full: "p1" }, 0);
  expect(w).toMatchObject({ ids: ["p2", "p1"], selected: "p2", full: undefined });
  expect(fit(w, 4).ids).toEqual(["p2", "p1", "p3", "p4"]);
  expect(fit({ ...w, selected: "p1", full: "p1" }, 1)).toMatchObject({ ids: ["p2"], selected: "p2", full: undefined });
});

it("lays out side-by-side, stacked and grid panels", () => {
  const w = { dir: "row" as const, col: 30, row: 50 };
  expect(tracks(w, 1)).toEqual({ gridTemplateColumns: "minmax(0,1fr)", gridTemplateRows: "minmax(0,1fr)" });
  expect(tracks(w, 2).gridTemplateColumns).toBe("minmax(0,70fr) 8px minmax(0,30fr)");
  expect(tracks({ ...w, dir: "column" }, 2).gridTemplateColumns).toBe("minmax(0,1fr)");
  expect(cell({ ...w, dir: "column" }, 2, 1)).toEqual({ gridColumn: 1, gridRow: 3 });
  expect([0, 1, 2].map(i => cell(w, 3, i))).toEqual([{ gridColumn: 1, gridRow: 1 }, { gridColumn: 3, gridRow: 1 }, { gridColumn: "1 / -1", gridRow: 3 }]);
});

it("swaps screen places without changing which panel holds which science", () => {
  let q = splitPanel(one, 0), w = insertId(workspace(1), 0, "row");
  q = { ...q, second: { field: "w", k: 4, storm: 1 }, analysis: { expr: "dbz*2", units: "" } };
  w = swap(w, "p1", "p0");
  expect(w).toMatchObject({ ids: ["p0", "p1"], order: ["p1", "p0"], selected: "p1" });
  expect([slot(w, 0), slot(w, 1)]).toEqual([1, 0]);
  expect(cell(w, 2, slot(w, 1))).toEqual({ gridColumn: 1, gridRow: 1 });
  expect(where(w, 2, slot(w, 0))).toBe("right");
  // Science is untouched: the primary keeps its layers wherever it sits.
  expect(q).toMatchObject({ fill: "dbz", fk: 2, overlays: one.overlays, analysis: { expr: "dbz*2" }, second: { field: "w", storm: 1 } });
  expect(where({ ...w, dir: "column" }, 2, 0)).toBe("top");
});

it("splits beside the swapped map and drops a closed map from the order", () => {
  let w = swap(insertId(workspace(1), 0, "row"), "p0", "p1");   // screen: p1 p0
  w = insertId(w, 1, "row");                                      // copy of panel 1 (p1) → p2
  expect(w.ids).toEqual(["p0", "p1", "p2"]);
  expect(w.order).toEqual(["p1", "p2", "p0"]);
  w = removeId(w, 0);                                              // close the primary p0
  expect(w).toMatchObject({ ids: ["p1", "p2"], order: ["p1", "p2"] });
  expect(fit(w, 3).order).toEqual(["p1", "p2", "p3"]);
  expect(fit({ ...w, full: "p2" }, 1)).toMatchObject({ ids: ["p1"], order: ["p1"], full: undefined });
});

it("resets geometry and order but keeps identities and selection", () => {
  const w = { ...swap(insertId(workspace(1), 0, "column"), "p0", "p1"), col: 30, row: 70, full: "p0" };
  expect(resetWorkspace(w)).toMatchObject({ dir: "row", col: 50, row: 50, ids: ["p0", "p1"], order: ["p0", "p1"], selected: "p1", full: undefined });
});

it("saves order as panel indices and loads old and new layouts", () => {
  const w = { ...swap(fit(workspace(1), 3), "p0", "p2"), dir: "column" as const, col: 35 };
  const saved = saveLayout(w);
  expect(saved).toEqual({ dir: "column", col: 35, row: 50, order: [2, 1, 0] });
  const fresh = fit({ ...workspace(1), ids: [], order: [], next: 7 }, 3);
  expect(loadLayout({ ...fresh, full: "p8" }, saved)).toMatchObject({ order: ["p9", "p8", "p7"], dir: "column", col: 35, full: undefined });
  expect(loadLayout(fresh, { dir: "row", col: 40, row: 60 }).order).toEqual(fresh.ids);
});

it("rejects saved orders with bad indices, duplicates or the wrong count", () => {
  const l = { dir: "row", col: 50, row: 50 };
  expect(validLayout(l, 2)).toBe(true);
  expect(validLayout({ ...l, order: [1, 0] }, 2)).toBe(true);
  for (const order of [[0, 0], [0, 2], [0], [0, 1, 2], [0.5, 1], [-1, 0], "01", null])
    expect(validLayout({ ...l, order }, 2)).toBe(false);
  expect(validLayout({ ...l, col: 90 }, 2)).toBe(false);
});

it("places section, sounding and series tiles beside maps and saves them by kind", () => {
  let w = addTile(workspace(1), "sounding");
  expect(w).toMatchObject({ ids: ["p0"], tiles: [{ id: "t1", kind: "sounding" }], order: ["p0", "t1"], selected: "p0" });
  expect(addTile(w, "sounding")).toBe(w); // (one per kind)
  w = insertId(w, 0, "column"); // a second map goes next to its source, the tile stays
  expect(w.order).toEqual(["p0", "p2", "t1"]);
  expect(w.dir).toBe("row");
  w = addTile(w, "series");
  expect(total(w)).toBe(4);
  expect(addTile(w, "section")).toBe(w); // (four views at most)
  const saved = saveLayout(w);
  expect(saved.order).toEqual([0, 1, "series", "sounding"]);
  expect(validLayout(saved, 2)).toBe(true);
  expect(validLayout({ ...saved, order: [0, 1, "sounding", "sounding"] }, 2)).toBe(false);
  expect(validLayout({ ...saved, order: [0, "series", "sounding"] }, 2)).toBe(false);
  expect(validLayout({ ...saved, order: [0, 1, "plot"] }, 2)).toBe(false);
  const back = loadLayout(fit(workspace(1), 2), saved);
  expect(back.tiles.map(t => t.kind).sort()).toEqual(["series", "sounding"]);
  expect(back.order.map(id => back.ids.includes(id) ? back.ids.indexOf(id) : tileOf(back, "series")?.id === id ? "series" : "sounding")).toEqual(saved.order);
  // more maps take a tile's place; removing a map keeps the tile
  expect(fit(w, 3).tiles).toHaveLength(1);
  expect(removeId(w, 1)).toMatchObject({ ids: ["p0"], order: ["p0", ...w.order.filter(id => id.startsWith("t"))] });
  const gone = removeTile({ ...w, full: "t1" }, "t1");
  expect(gone).toMatchObject({ full: undefined });
  expect(gone.order).not.toContain("t1");
  expect(resetWorkspace(swap(w, "p0", "t1")).order).toEqual(["p0", "p2", "t1", tileOf(w, "series")!.id]);
});

it("promotes the displayed output and keeps other panels on their actual times",()=>{
  const copy=splitPanel({...one,analysis:{expr:"w*2",units:"m/s"}},0);
  const promoted=closePanel({...copy,second:{...copy.second!,hold:1},extra:[{field:"w",k:1,dt:1}]},0);
  expect(promoted).toMatchObject({t:1,contour:"w",ck:5,levels:"5",overlays:one.overlays,analysis:{expr:"w*2"}});
  expect(promoted.t+promoted.second!.dt!).toBe(4);
  expect(closePanel({...copy,second:{...copy.second!,dt:-1}},0).t).toBe(2);
});

it("nests splits, keeps the tree through tiles, swaps and closing, and saves it by slot", () => {
  let w = insertId(workspace(1), 0, "row");             // p0 | p1
  w = insertId({ ...w, ids: w.ids }, 1, "column");      // p0 | (p1 / p2)
  expect(leaves(arrangement(w))).toEqual(["p0", "p1", "p2"]);
  expect(placeViews(arrangement(w)).rects.p2).toEqual({ x: 50, y: 50, w: 50, h: 50 });
  w = addTile({ ...w, selected: "p0" }, "sounding");    // (p0 | t) | (p1 / p2)
  const tile = tileOf(w, "sounding")!.id;
  expect(leaves(arrangement(w))).toEqual(["p0", tile, "p1", "p2"]);
  const saved = saveLayout(w);
  expect(validLayout(saved, 3)).toBe(true);
  expect(leaves(saved.tree!)).toEqual(["map:0", "sounding", "map:1", "map:2"]);
  const fresh = fit({ ...workspace(1), ids: [], order: [], next: 20 }, 3);
  const back = loadLayout(fresh, saved);
  expect(leaves(arrangement(back))).toEqual(["p20", tileOf(back, "sounding")!.id, "p21", "p22"]);
  expect(leaves(arrangement(swap(w, "p0", "p2")))).toEqual(["p2", tile, "p1", "p0"]);
  const closed = removeTile(removeId(w, 1), tile);
  expect(leaves(arrangement(closed))).toEqual(["p0", "p2"]);
  expect(validLayout({ ...saved, tree: { id: "map:0" } }, 3)).toBe(false);
  expect(resetWorkspace(w).tree).toBeUndefined();
});

it("applies the same inspector to a frozen map without mutating its source",()=>{
  const two=splitPanel(one,0);
  two.second!.hold=2;
  const edit=panelQuery(two,1);
  const next=updatePanel(two,1,{...edit,contour:"th",ck:3,levels:"2",overlays:[],
    wind:{frame:"ground",style:"barbs",k:1}});
  expect(next.second?.hold).toBe(2);
  expect(panelQuery(next,1)).toMatchObject({contour:"th",ck:3,levels:"2",overlays:[],wind:{style:"barbs"}});
  expect(next.contour).toBe("w");
  expect(next.wind).toBeUndefined();
  expect(next.overlays).toEqual(one.overlays);
  expect(closePanel(next,0)).toMatchObject({contour:"th",wind:{style:"barbs"}});
});

it("counts the 3D view toward the four views and saves it with the layout", () => {
  let w = addTile(workspace(1), "scene");
  w = addTile(addTile(w, "section"), "sounding");
  expect(total(w)).toBe(MAX_PANELS);
  expect(addTile(w, "series")).toBe(w);
  const saved = saveLayout(w);
  expect(saved.order).toContain("scene");
  expect(validLayout(saved, 1)).toBe(true);
  expect(loadLayout(workspace(1), saved).tiles.map(t => t.kind).sort()).toEqual(["scene", "section", "sounding"]);
});

it("builds each layout preset from the open views, filling new panels with copies of the selected map", () => {
  const w1 = workspace(1), rects = (w: typeof w1) => placeViews(arrangement(w)).rects;
  const four = layoutPreset(one, w1, "four");
  expect(panels(four.q).map(p => p.field)).toEqual(["dbz", "dbz", "dbz"]);
  expect(panels(four.q)[0].layers).toMatchObject({ contour: "w", ck: 5, levels: "5" });
  expect(Object.values(rects(four.w)).map(r => [r.w, r.h])).toEqual(Array(4).fill([50, 50]));
  for (const preset of ["one", "row", "column", "four"] as const) expect(presetOf(layoutPreset(one, w1, preset).w)).toBe(preset);
  // Two maps with map 2 selected: both stay when stacked; one panel keeps the selected one.
  const two = { ...splitPanel(one, 0), second: { field: "w", k: 1 } }, sel = insertId(w1, 0, "row");
  const alone = layoutPreset(two, sel, "one");
  expect(alone.q).toMatchObject({ mode: "map", fill: "w", fk: 1, second: undefined });
  expect(alone.w.ids).toEqual([sel.ids[1]]);
  const stacked = layoutPreset(two, sel, "column");
  expect(stacked.q).toMatchObject({ fill: "dbz", second: { field: "w", k: 1 } });
  expect(stacked.w).toMatchObject({ ids: sel.ids, selected: sel.selected });
  // Other views count as panels and stay while there is room.
  const tiled = addTile(addTile(w1, "section"), "sounding");
  const out = layoutPreset(one, tiled, "four");
  expect([total(out.w), out.w.ids.length, out.w.tiles.length]).toEqual([MAX_PANELS, 2, 2]);
  expect(layoutPreset(one, tiled, "row").w).toMatchObject({ ids: w1.ids, tiles: [{ kind: "sounding" }] });
});

it("changes what a panel shows in its place", () => {
  const { q, w } = layoutPreset(one, workspace(1), "four"), rects = (x: typeof w) => placeViews(arrangement(x)).rects;
  const id = w.ids[2], scene = changeView(q, w, id, "scene"), tile = tileOf(scene.w, "scene")!;
  expect(scene.q.scene).toBe(true);
  expect(panels(scene.q)).toHaveLength(2);
  expect(scene.w.ids).toEqual(w.ids.filter(o => o !== id));
  expect(rects(scene.w)[tile.id]).toEqual(rects(w)[id]);
  expect(changeView(scene.q, scene.w, w.ids[1], "scene").w).toBe(scene.w); // (one 3D view)
  const section = changeView(scene.q, scene.w, tile.id, "section");
  expect([section.q.scene, section.w.tiles.map(t => t.kind)]).toEqual([undefined, ["section"]]);
  const back = changeView(scene.q, scene.w, tile.id, "map");
  expect([back.q.scene, panels(back.q).length, back.w.tiles]).toEqual([undefined, 3, []]);
  expect(rects(back.w)[back.w.selected]).toEqual(rects(w)[id]);
  // Map 1 can change (the next map leads), but the last map cannot.
  const led = changeView({ ...splitPanel(one, 0), second: { field: "w", k: 1 } }, workspace(2), "p0", "scene");
  expect(led.q).toMatchObject({ fill: "w", fk: 1, scene: true, mode: "map" });
  expect(led.w).toMatchObject({ ids: ["p1"], selected: "p1" });
  expect(changeView(led.q, led.w, "p1", "series").w).toBe(led.w);
});

it("keeps filled-contour bands per map and redraws them without a map request", () => {
  const one: MapQuery = { t: 0, fill: "dbz", fk: 1, contour: "w", ck: 2, levels: "5", maxpix: 900, bands: 20 };
  const two = splitPanel(one, 0);
  expect(panelQuery(two, 1).bands).toBe(20);
  const own = updatePanel(two, 1, { ...panelQuery(two, 1), bands: undefined });
  expect([own.bands, panelQuery(own, 1).bands]).toEqual([20, undefined]);
  expect(panelQuery(splitPanel({ ...one, bands: undefined }, 0), 1).bands).toBeUndefined(); // (map 1's bands never leak)
  expect(closePanel(two, 0).bands).toBe(20);
  expect(contourStyleOnly(two, own)).toBe(true);
  expect(contourStyleOnly(one, { ...one, bands: 5 })).toBe(true);
  expect(contourStyleOnly(one, { ...one, bands: 5, fk: 0 })).toBe(false);
});

it("preserves a 3D tile through splits and closes, and counts it toward the limit", () => {
  const start={...one,scene:true};
  const two=splitPanel(start,0);
  const three=splitPanel(two,1);
  expect(panels(three)).toHaveLength(2);
  expect(splitPanel(three,0)).toBe(three);
  expect(closePanel(two,1).scene).toBe(true);
  const w=addTile(workspace(1),"scene");
  expect(layoutPreset(start,w,"row").q).toMatchObject({scene:true,mode:"map"});
  expect(layoutPreset(start,w,"one").q.scene).toBeUndefined();
  const four=layoutPreset(start,w,"four");
  expect(four.q.scene).toBe(true);
  expect(panels(four.q)).toHaveLength(2);
  expect(total(four.w)).toBe(4);
});

it("promotes a map in place and preserves layers, output times, frozen maps and section ownership",()=>{
  const w=workspace(4);
  const q:MapQuery={...one,mode:"linked",primaryStorm:0,relative:{panel:0,origin:[1,2]},
    second:{field:"th",k:1,dt:-1},extra:[{field:"w",k:2,dt:2,storm:1,view:[1,3,1,3]},
      {field:"u",k:2,hold:4,cursor:false}]};
  const next=makeLeader(q,w,2,10);
  if(typeof next==="string") throw Error(next);
  expect(next.q).toMatchObject({fill:"w",t:5,primaryStorm:1,view:[1,3,1,3],relative:{panel:2},line:one.line});
  expect(next.q.overlays).toBeUndefined();
  expect(panels(next.q)[0].dt).toBe(-3);
  expect(panels(next.q)[1]).toMatchObject({field:"dbz",storm:0,dt:-2,layers:{overlays:one.overlays}});
  expect(panels(next.q)[2]).toEqual(q.extra![1]);
  expect(slot(next.w,0)).toBe(slot(w,2));
  expect(next.w.selected).toBe(w.ids[2]);
  expect(saveLayout(loadLayout(workspace(4),saveLayout(next.w)))).toEqual(saveLayout(next.w));
  expect(q.t).toBe(3);
});

it("unfreezes the new leader and explains gaps and unreachable offsets",()=>{
  const q:MapQuery={...one,mode:"linked",scene:true,second:{field:"u",k:1,hold:0}};
  expect(makeLeader(q,workspace(2),1,5)).toMatchObject({q:{t:0,scene:true,second:{dt:3}}});
  const gap={...q,extra:[{field:"v",k:0,dt:3}]};
  expect(makeLeader(gap,workspace(3),2,5)).toMatch(/output/);
  expect(makeLeader(gap,workspace(3),1,5)).toMatch(/offsets/);
});

it("joins group B at its existing output and extent, then updates peers independently",()=>{
  const first={field:"w",k:0,timeGroup:"B" as const,hold:0,extentGroup:"B" as const,view:one.view};
  const other={field:"dbz",k:1};
  const q:MapQuery={...one,mode:"linked",second:first,extra:[other,other]};
  const joined=changeLinks(q,2,{...other,timeGroup:"B",hold:2,extentGroup:"B",view:[1,2,3,4]});
  expect(panels(joined)[1]).toMatchObject({hold:0,view:one.view});
  const moved=changeLinks(joined,2,{...panels(joined)[1],hold:2,view:[1,2,3,4]});
  expect(moved.second).toMatchObject({hold:2,view:[1,2,3,4],field:"w"});
  expect(moved.t).toBe(one.t);
  expect(panels(moved)[2]).toEqual(other);
  const left=changeLinks(moved,1,{...moved.second!,timeGroup:undefined,hold:1});
  expect(panels(left)[1].hold).toBe(2);
});

it("freezes the displayed output even during an offset step and releases it on relink",()=>{
  const item={field:"dbz",k:2,dt:-1};
  const frozen=timeLink(item,"hold",0);
  expect(frozen.hold).toBe(0);
  expect(frozen.dt).toBeUndefined();
  expect(timeLink(frozen,"",0).hold).toBeUndefined();
  expect(timeLink(item,"B",2)).toMatchObject({timeGroup:"B",hold:2});
});

it("uses the section owner's output, including zero, and hides gaps and other runs",()=>{
  const q={...splitPanel(one,0),second:{field:"w",k:0,hold:0},extra:[
    {field:"w",k:1,dt:-1},{field:"w",k:2,folder:"other"}]};
  expect(sectionOutput(q,0,5)).toBe(3);
  expect(sectionOutput(q,1,5)).toBe(0);
  expect(sectionOutput(q,2,5)).toBe(2);
  expect(sectionOutput({...q,t:0},2,5)).toBeUndefined();
  expect(sectionOutput(q,3,5)).toBeUndefined();
});

it("remaps frozen times after inserted or missing outputs, preferring the earlier tie",()=>{
  expect(refreshedHold(1,[0,20],[0,10,20])).toBe(2);
  expect(refreshedHold(1,[0,20],[0,10,30])).toBe(1);
  expect(refreshedHold(undefined,[0,20],[0])).toBeUndefined();
});

it("protects the reachable timeline on leader removal and reindexes the surviving section",()=>{
  const q:MapQuery={...splitPanel(one,0),second:{field:"w",k:0,hold:0},
    extra:[{field:"w",k:0,dt:2}],relative:{panel:2,origin:[0,0]}};
  expect(promotionError(q,5)).toMatch(/offsets/);
  expect(promotionError(q,6)).toBeUndefined();
  expect(closePanel(q,0)).toMatchObject({line:one.line,relative:{panel:1},second:{dt:5}});
  expect(promotionError({...q,second:{field:"w",k:0,dt:2}},5)).toMatch(/output/);
  expect(promotionError({...q,extra:[{field:"w",k:0,hold:4}]},5)).toBeUndefined();
});

it("pauses hidden 3D work and retains the owning map for a maximized section",()=>{
  const w=addTile(addTile(workspace(2),"scene"),"section");
  const scene=tileOf(w,"scene")!.id, owner=w.ids[1];
  expect(needsView(w,scene)).toBe(true);
  expect(needsView({...w,full:w.ids[0]},scene)).toBe(false);
  expect(needsView({...w,full:scene},scene)).toBe(true);
  const full=tileOf(w,"section")!.id;
  expect(needsView({...w,full},owner,owner)).toBe(true);
  expect(needsView({...w,full},scene,owner)).toBe(false);
});

it("redraws changed arrow references locally but fetches new wind levels",()=>{
  const wind={frame:"ground",style:"arrows" as const,k:0};
  const q={...one,wind};
  expect(contourStyleOnly(q,{...q,wind:{...wind,ref:10}})).toBe(true);
  expect(contourStyleOnly(q,{...q,wind:{...wind,ref:10,k:1}})).toBe(false);
  expect(contourStyleOnly(q,{...q,wind:{...wind,color:"#ff0000",density:2}})).toBe(true);
  expect(contourStyleOnly(q,{...q,wind:{...wind,color:"#ff0000",vector:"hvort"}})).toBe(false);
  const two=splitPanel(q,0);
  expect(contourStyleOnly(two,updatePanel(two,1,{...q,wind:{...wind,ref:15}}))).toBe(true);
});
