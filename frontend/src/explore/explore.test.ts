import {tokenAt} from "./Analysis";
import {centered,moveEnd,moveLine,relativeLine} from "./Tracking";
import { expect, it } from "vitest";
import { restore, settings } from "./explore";
import { addTile, makeLeader, panels, presetOf, saveLayout, workspace } from "./workspace";
import { sceneDefaults, sceneQueries } from "../shared/Layers";
import { playStep } from "./latest";
import { mapUrl, panelTime, panelTiming } from "../shared/api";

const run = {
  path: "/demo", model: "example", nk: 2, times: [0, 600], z: [0.1, 0.3],
  fields: [{ name: "w", label: "Wind", group: "Wind", units: "m/s", ndim: 3 }],
};
const q = { mode: "scene" as const, t: 1, fill: "w", fk: 0, contour: "w", ck: 1,
  iso: 0.05, sigma: 0.5, levels: "-10:10:5", maxpix: 900 };
const view = { x0: -10, x1: 5, y0: 0, y1: 12 };
const camera = { position: [0, -20, 15], target: [1, 1, 0] };
const state = settings(run, q, view, camera);

it("restores the actual time, bounds and camera after indices change", () => {
  const result = restore(JSON.stringify(state), { ...run, times: [0, 300, 600] }, 800);
  expect(result).toEqual({ query: { ...q, t: 2, view: [-10, 5, 0, 12], maxpix: 800 }, camera });
});

it("restores a map with contours off", () => {
  const data = settings(run, { ...q, mode: "map", contour: "" }, view);
  expect(restore(JSON.stringify(data), run, 900).query.contour).toBe("");
});

it("rejects incompatible settings before changing the selection", () => {
  for (const change of [{ atmo3d_explore: 2 }, { path: "/other" }, { time: 10 }, { fk: -1 },
    { cz: 1 }, { fill: "missing" }, { contour: "" }, { levels: "0:1:0" },
    { box: [0, 0, 0, 1] }, { camera: null }, { sigma: -1 }, { iso: null }]) {
    expect(() => restore(JSON.stringify({ ...state, ...change }), run, 900)).toThrow();
  }
});

it("restores native sweep indices without treating them as heights", () => {
  const radar = { ...run, z: undefined };
  const data = settings(radar, { ...q, mode: "map", contour: "" }, view);
  expect(restore(JSON.stringify(data), radar, 900).query.fk).toBe(0);
  expect(() => restore(JSON.stringify({ ...data, mode: "scene" }), radar, 900)).toThrow();
});

it("preserves the extra linked panels and transect and rejects invalid levels", () => {
  const extra = [{ field: "w", k: 0 }, { field: "w", k: 1 }];
  const saved = settings(run, { ...q, mode: "linked", extra, line: [0, 1, 2, 3] }, view);
  expect(restore(JSON.stringify(saved), run, 900).query).toMatchObject({ extra, line: [0, 1, 2, 3] });
  expect(restore(JSON.stringify({ ...saved, extra: [extra[0]] }), run, 900).query.extra).toEqual([extra[0]]);
  expect(() => restore(JSON.stringify({ ...saved, extra: [] }), run, 900)).toThrow();
  expect(() => restore(JSON.stringify({ ...saved, extra: [...extra, extra[0]] }), run, 900)).toThrow();
  expect(() => restore(JSON.stringify({ ...saved, line: [1, 2, 1, 2] }), run, 900)).toThrow();
  extra[1].k = 2;
  expect(() => restore(JSON.stringify(saved), run, 900)).toThrow();
});

it("keeps independent second-map fields and fixed scales", () => {
  const second = { field: "w", k: 0, bounds: [-4, 8] as [number, number] };
  const saved = settings(run, { ...q, mode: "linked", bounds: [0, 5], second }, view);
  expect(restore(JSON.stringify(saved), run, 900).query).toMatchObject({ bounds: [0, 5], second });
  second.bounds = [8, 8];
  expect(() => restore(JSON.stringify(saved), run, 900)).toThrow();
});

it("restores stacks, wind and surfaces and rejects unavailable frames", () => {
  const source = {...run,wind_frames:["ground"]};
  const wind = {frame:"ground",style:"barbs" as const,k:0};
  const overlays = [{field:"w",k:1,cmap:"plasma",opacity:.3,hidden:false}];
  const surfaces = [{field:"w",iso:12,color:"#0088aa",opacity:.8}];
  const saved = settings(source,{...q,wind,overlays,surfaces,contour:""},view,camera);
  expect(restore(JSON.stringify(saved),source,900).query).toMatchObject({wind,overlays,surfaces});
  expect(()=>restore(JSON.stringify(saved),run,900)).toThrow();
  overlays[0].opacity=3;
  expect(()=>restore(JSON.stringify(saved),source,900)).toThrow();
});

it("saves exact native IDs and rejects invalid parcel sets",()=>{
  const source={...run,native_parcels:true};
  const parcels={active:0,sets:[{name:"Set 1",ids:[0,11],matched:5,time:600}]};
  const saved=settings(source,{...q,parcels},view,camera);
  expect(restore(JSON.stringify(saved),source,900).query.parcels).toEqual(parcels);
  expect(()=>restore(JSON.stringify(saved),run,900)).toThrow();
  parcels.sets[0].ids=[0,0];
  expect(()=>restore(JSON.stringify(saved),source,900)).toThrow();
});

it("restores a 3D seed box and rejects boxes outside the run",()=>{
  const source={...run,streamlines:true,wind_frames:["ground"],
    extent:[-10,10,-10,10] as [number,number,number,number]};
  const stream={frame:"ground",n:6,z:1,box:[-5,3,-4,6] as [number,number,number,number]};
  const saved=settings(source,{...q,stream},view,camera);
  expect(restore(JSON.stringify(saved),source,900).query.stream).toEqual(stream);
  stream.box[1]=11;
  expect(()=>restore(JSON.stringify(saved),source,900)).toThrow();
});

it("restores volume and surface winds only for compatible grids",()=>{
  const source={...run,scene_layers:true,wind_frames:["ground"]};
  const volume={field:"w",opacity:.6};
  const saved=settings(source,{...q,volume,arrows:"ground"},view,camera);
  expect(restore(JSON.stringify(saved),source,900).query).toMatchObject({volume,arrows:"ground"});
  expect(()=>restore(JSON.stringify(saved),run,900)).toThrow();
  volume.opacity=2;
  expect(()=>restore(JSON.stringify(saved),source,900)).toThrow();
});

it("keeps exact IDs separate from the parcel search recipe",()=>{
  const source={...run,native_parcels:true};
  const rule={shape:"sphere" as const,center_z:2,first:true,sampling:"random" as const,seed:13,x:0,y:1,radius:5,bottom:0,top:3,cap:10,where:[{var:"w",min:5,max:null}]};
  const parcels={active:0,sets:[{name:"Core",ids:[0,11],matched:5,time:600,rule}]};
  const saved=settings(source,{...q,parcels},view,camera);
  expect(restore(JSON.stringify(saved),source,900).query.parcels).toEqual(parcels);
  rule.seed=-1;
  expect(()=>restore(JSON.stringify(saved),source,900)).toThrow(/parcel/);
  rule.seed=13;
  rule.radius=-1;
  expect(()=>restore(JSON.stringify(saved),source,900)).toThrow(/parcel/);
});

it("restores separate storm fixes and motion only on a matching timeline", () => {
  const source={...run,track_metrics:{Updraft:"w"},storm_winds:true,wind_frames:["ground"],
    extent:[-10,10,-10,10] as [number,number,number,number]};
  const fix={x:1,y:2,source:"manual" as const,motion:[0,0] as [number,number]};
  const storms={active:1,times:source.times,tracks:[{0:{...fix,motion:undefined},1:fix}, {0:fix,1:fix}]};
  const doc=settings(source,{...q,wind:{frame:"storm",style:"barbs",k:1}},view,camera,storms);
  const text=JSON.stringify(doc);
  expect(restore(text,{...source,times:[0,600,900]},900).storms).toEqual(storms);
  expect(()=>restore(text,{...source,times:[0,300,600]},900)).toThrow(/track/);
  expect(()=>restore(text.replace('"x":1','"x":100'),source,900)).toThrow(/track/);
  expect(()=>restore(text.replace('[0,0]','[null,0]'),source,900)).toThrow(/track/);
});

it("moves one end of a section inside the grid, fixed or following a storm",()=>{
  const extent:[number,number,number,number]=[-10,10,-10,10];
  const line:[number,number,number,number]=[-1,0,1,0];
  expect(moveEnd(line,0,[-3,2],extent)).toEqual([-3,2,1,0]);
  expect(moveEnd(line,2,[30,-30],extent)).toEqual([-1,0,10,-10]);
  const fixed={...q,line};
  expect(moveLine(fixed,line,[-1,0,4,5]).line).toEqual([-1,0,4,5]);
  expect(moveLine(fixed,line,[1,0,1,0])).toBe(fixed); // (no length)
  const storm={1:{x:3,y:0,source:"manual" as const}};
  const follows={...q,t:1,line,relative:{panel:0,origin:[0,0] as [number,number]}};
  const drawn=relativeLine(follows,storm,extent)!;
  const moved=moveLine(follows,drawn,moveEnd(drawn,2,[6,5],extent));
  expect(moved.relative).toEqual(follows.relative);
  expect(relativeLine(moved,storm,extent)).toEqual([2,0,6,5]);
});

it("follows independent fixes and hides only unavailable relative sections",()=>{
  const extent:[number,number,number,number]=[-10,10,-10,10];
  const source={...run,track_metrics:{Updraft:"w"},extent};
  const start={x:0,y:0,source:"manual" as const};
  const east={...start,x:3}, west={...start,x:-3};
  const storms={active:1,following:true,times:run.times,tracks:[{0:start,1:east},{0:start,1:west}]};
  const saved=settings(source,{...q,mode:"linked",primaryStorm:0,second:{field:"w",k:0,storm:1,offset:[1,-2]},
    relative:{panel:1,origin:[0,0]},line:[-1,0,1,0]},view,undefined,storms);
  const restored=restore(JSON.stringify(saved),source,900);
  const query=restored.query;
  expect(restored.storms).toEqual(storms);
  expect(query.primaryStorm).toBe(0);
  expect(query.second?.storm).toBe(1);
  expect(centered([-2,2,-1,1],west,query.second?.offset)).toEqual([-4,0,-3,-1]);
  expect(relativeLine(query,storms.tracks[1],extent)).toEqual([-4,0,-2,0]);
  expect(relativeLine(query,storms.tracks[0],extent)).toEqual([2,0,4,0]);
  expect(relativeLine(query,{},extent)).toBeUndefined();
  expect(relativeLine(query,{1:{...east,x:10}},extent)).toBeUndefined();
  for(const change of [{primaryStorm:2},{second:{...saved.second,storm:-1}},
    {second:{...saved.second,offset:[0,null]}},{relative:{panel:2,origin:[0,0]}}])
    expect(()=>restore(JSON.stringify({...saved,...change}),source,900)).toThrow(/storm/);
});

it("completes only the field token around the caret",()=>{
  expect(tokenAt("abs(ddz.theta) + w",10)).toEqual({prefix:"th",start:8,end:13});
  expect(tokenAt("w + ",4)).toEqual({prefix:"",start:4,end:4});
});

it("restores the expression and exact swath times and rejects unavailable outputs",()=>{
  const analysis={expr:"2 * w",units:"m/s",reduce:{op:"max" as const,t0:0,t1:600,every:1}};
  const doc=settings(run,{...q,analysis},view,camera);
  expect(restore(JSON.stringify(doc),run,900).query.analysis).toEqual(analysis);
  for(const change of [{t0:60},{t1:-1},{every:0},{op:"bogus"}]){
    const bad={...doc,analysis:{...analysis,reduce:{...analysis.reduce,...change}}};
    expect(()=>restore(JSON.stringify(bad),run,900)).toThrow(/analysis/);
  }
});

it("restores large native selections and uncapped derived filters",()=>{
  const source={...run,native_parcels:true};
  const rule={x:0,y:1,radius:5,bottom:0,top:3,cap:0,where:[{var:"zetatilt",min:0,max:null}]};
  const ids=Array.from({length:2000},(_,i)=>i);
  const parcels={active:0,sets:[{name:"Core",ids,matched:ids.length,time:600,rule}]};
  const doc=settings(source,{...q,parcels},view,camera);
  expect(restore(JSON.stringify(doc),source,900).query.parcels).toEqual(parcels);
  rule.where[0].var="mtime";
  expect(()=>restore(JSON.stringify(doc),source,900)).toThrow(/parcel/);
});

it("restores a saved panel layout and keeps older files without one", () => {
  const layout = { dir: "column" as const, col: 50, row: 35 };
  const saved = settings(run, { ...q, mode: "linked", contour: "", second: { field: "w", k: 1 } }, view, undefined, undefined, layout);
  expect(restore(JSON.stringify(saved), run, 900).layout).toEqual(layout);
  expect(restore(JSON.stringify({ ...saved, layout: undefined }), run, 900).layout).toBeUndefined();
  expect(() => restore(JSON.stringify({ ...saved, layout: { ...layout, row: 95 } }), run, 900)).toThrow();
  const ordered = { ...saved, layout: { ...layout, order: [1, 0] } };
  expect(restore(JSON.stringify(ordered), run, 900).layout).toEqual({ ...layout, order: [1, 0] });
  expect(() => restore(JSON.stringify({ ...saved, layout: { ...layout, order: [0, 1, 2] } }), run, 900)).toThrow("layout");
  expect(() => restore(JSON.stringify({ ...saved, layout: { ...layout, order: [1, 1] } }), run, 900)).toThrow("layout");
});

it("keeps a section's own field with contours off and reopens older documents with their contour", () => {
  const two = { ...run, fields: [...run.fields, { name: "dbz", label: "Reflectivity", group: "Radar", units: "dBZ", ndim: 3 },
    { name: "cref", label: "Composite", group: "Radar", units: "dBZ", ndim: 2 }] };
  const line: [number, number, number, number] = [0, 1, 2, 3];
  const saved = settings(two, { ...q, mode: "map", contour: "", line, section: "dbz" }, view);
  expect(restore(JSON.stringify(saved), two, 900).query).toMatchObject({ contour: "", line, section: "dbz" });
  const legacy = { ...saved, contour: "w", section: undefined };
  expect(restore(JSON.stringify(legacy), two, 900).query.section).toBe("w");
  for (const change of [{ section: "cref" }, { section: "missing" }, { section: undefined, contour: "" }])
    expect(() => restore(JSON.stringify({ ...saved, ...change }), two, 900)).toThrow(/section field/);
  expect(settings(two, { ...q, section: "dbz" }, view).section).toBeUndefined();
  const url = new URLSearchParams(mapUrl({ ...q, mode: "map", contour: "", line, section: "dbz" }).split("?")[1]);
  expect([url.get("contour"), url.get("section")]).toEqual(["", "dbz"]);
  expect(mapUrl({ ...q, section: "dbz" })).not.toContain("section=");
});

it("saves section layers with the transect and rejects unavailable ones", () => {
  const two = { ...run, fields: [...run.fields, { name: "dbz", label: "Reflectivity", group: "Radar", units: "dBZ", ndim: 3 },
    { name: "cref", label: "Composite", group: "Radar", units: "dBZ", ndim: 2 }] };
  const line: [number, number, number, number] = [0, 1, 2, 3];
  const sectionStyle = { top: 8, low: 0, high: 60, fills: [{ field: "dbz", opacity: 0.5, mask: { field: "w", op: ">=" as const, value: 1 } }],
    contours: [{ field: "dbz", levels: "auto", color: "#000000" }], minus: { t: 0 } };
  const saved = settings(two, { ...q, mode: "map", line, section: "dbz", sectionStyle }, view);
  expect(restore(JSON.stringify(saved), two, 900).query.sectionStyle).toEqual(sectionStyle);
  expect(settings(two, { ...q, sectionStyle }, view).sectionStyle).toBeUndefined(); // (no transect)
  for (const bad of [{ low: 1 }, { low: 2, high: 1 }, { fills: [{ field: "cref", opacity: 1 }] },
    { minus: { source: "other", t: 0 } }, { minus: { t: 99 } },
    { fills: [{ field: "dbz", opacity: 1, mask: { field: "cref", op: ">", value: 1 } }] },
    { fills: [{ field: "dbz", opacity: 1, mask: { field: "w", op: "==", value: 1 } }] }])
    expect(() => restore(JSON.stringify({ ...saved, sectionStyle: bad }), two, 900)).toThrow(/section layers/);
  const url = new URLSearchParams(mapUrl({ ...q, line, section: "dbz", sectionStyle }).split("?")[1]);
  expect(JSON.parse(url.get("section_style")!)).toEqual(sectionStyle);
  const separate = new URLSearchParams(mapUrl({...q,line,section:"dbz",sectionStyle},true).split("?")[1]);
  expect(separate.get("mode")).toBe("section");
  expect(separate.get("line")).toBe(line.join(","));
  expect(separate.get("section")).toBe("dbz");
  expect(JSON.parse(separate.get("section_style")!)).toEqual(sectionStyle);
  expect(separate.has("iso")).toBe(false);
  expect(mapUrl({ ...q, line, section: "dbz", sectionStyle: {} })).not.toContain("section_style");
});

it("keeps linked maps' time offsets and frozen outputs, and finds gaps", async () => {
  const { panelTime } = await import("../shared/api");
  expect([panelTime({ dt: -1 }, 3, 5), panelTime({ dt: 2 }, 3, 5), panelTime({ hold: 1 }, 4, 5), panelTime({}, 2, 5)])
    .toEqual([2, undefined, 1, 2]);
  const linked = { ...q, mode: "linked" as const, second: { field: "w", k: 0, dt: -1 }, extra: [{ field: "w", k: 1, hold: 0 }] };
  const saved = settings(run, linked, view);
  expect(restore(JSON.stringify(saved), run, 900).query).toMatchObject({ second: { dt: -1 }, extra: [{ hold: 0 }] });
  for (const second of [{ field: "w", k: 0, dt: 0.5 }, { field: "w", k: 0, hold: 9 }, { field: "w", k: 0, dt: 1, hold: 0 }])
    expect(() => restore(JSON.stringify({ ...saved, second }), run, 900)).toThrow(/linked time/);
});

it("rebinds a session to another dataset by nearest time and height, leaving storms out", () => {
  const saved = { ...settings(run, { ...q, mode: "map", contour: "w", t: 1 }, view), storms: { active: 0, tracks: [{}], times: [0, 600] } };
  const other = { ...run, path: "/other", times: [0, 550, 1200], z: [0.12, 0.29, 1] };
  expect(() => restore(JSON.stringify(saved), other, 900)).toThrow(/Open the saved run first/);
  const back = restore(JSON.stringify(saved), other, 900, true);
  expect(back.query).toMatchObject({ t: 1, fk: 0, ck: 1, fill: "w" });
  expect(back.storms).toBeUndefined();
  expect(back.notes).toEqual(["nearest output time", "storms, parcel sets and storm-following left out"]);
});

it("validates a copied map's contour, analysis and overlays on reload",()=>{
  const layers={contour:"w",ck:1,levels:"5",analysis:{expr:"w*2",units:"m/s"},
    overlays:[{field:"w",k:1,hidden:false,opacity:.4}]};
  const file=settings(run,{...q,mode:"linked",second:{field:"w",k:0,layers}},view);
  expect(restore(JSON.stringify(file),run,900).query.second?.layers).toEqual(layers);
  layers.overlays[0].opacity=2;
  expect(()=>restore(JSON.stringify(file),run,900)).toThrow(/linked layers/);
});

it("restores overlay masks, linked map windows, cursor links and set display; older files stay valid",()=>{
  const mask={field:"w",k:1,op:">=" as const,value:2};
  const overlays=[{field:"w",k:0,opacity:.5,hidden:false,mask}];
  const second={field:"w",k:0,view:[-5,5,0,10] as [number,number,number,number],cursor:false as const,layers:{contour:"",ck:0,levels:"5",overlays}};
  const file=settings(run,{...q,mode:"linked",overlays,second},view);
  const back=restore(JSON.stringify(file),run,900).query;
  expect(back.overlays?.[0].mask).toEqual(mask);
  const grouped={...file,second:{...second,cursor:"B",scaleGroup:"A"}};
  expect(restore(JSON.stringify(grouped),run,900).query.second).toMatchObject({cursor:"B",scaleGroup:"A"});
  expect(()=>restore(JSON.stringify({...file,second:{...second,scaleGroup:"C"}}),run,900)).toThrow(/scale group/);
  expect(back.second).toMatchObject({view:[-5,5,0,10],cursor:false});
  expect(restore(JSON.stringify(settings(run,{...q,mode:"linked",second:{field:"w",k:0}},view)),run,900).query.second?.view).toBeUndefined();
  for(const bad of [{...second,view:[5,-5,0,10]},{...second,view:[0,1,2]},{...second,cursor:true}])
    expect(()=>restore(JSON.stringify({...file,second:bad}),run,900)).toThrow(/window/);
  for(const m of [{...mask,field:"missing"},{...mask,k:5},{...mask,op:"=="}])
    expect(()=>restore(JSON.stringify({...file,overlays:[{...overlays[0],mask:m}]}),run,900)).toThrow(/overlays/);
  expect(mapUrl({...q,mode:"map",mask})).toContain("mask=%7B%22field%22%3A%22w%22");
});

it("keeps a 3D area separate from the map viewport",()=>{
  const extent:[number,number,number,number]=[-10,10,-10,10];
  const sceneBox:typeof extent=[-4,3,-2,5];
  const source={...run,extent};
  const saved=settings(source,{...q,sceneBox},view,camera);
  const restored=restore(JSON.stringify(saved),source,900).query;
  expect(restored.sceneBox).toEqual(sceneBox);
  expect(new URL(mapUrl(restored),"http://localhost").searchParams.get("scene_box")).toBe("-4,3,-2,5");
  expect(()=>restore(JSON.stringify({...saved,sceneBox:[-11,3,-2,5]}),source,900)).toThrow();
});

it("opens older linked and four-map files unchanged under the Layout menu", () => {
  const second = { field: "w", k: 0 }, extra = [{ field: "w", k: 1 }, { field: "w", k: 0 }];
  for (const [file, shown] of [[{ ...q, mode: "linked" as const, second }, "row"], [{ ...q, mode: "linked" as const, second, extra }, "four"]] as const) {
    const query = restore(JSON.stringify(settings(run, file, view)), run, 900).query;
    expect(query).toMatchObject({ mode: "linked", second, extra: "extra" in file ? extra : undefined });
    expect(presetOf(workspace(1 + panels(query).length))).toBe(shown);
  }
});

it("saves each map's filled-contour bands and rejects counts outside 5–40", () => {
  const file = settings(run, { ...q, mode: "linked", bands: 15, second: { field: "w", k: 0, layers: { contour: "", ck: 0, levels: "5", bands: 40 } } }, view);
  const back = restore(JSON.stringify(file), run, 900).query;
  expect([back.bands, back.second?.layers?.bands]).toEqual([15, 40]);
  expect(restore(JSON.stringify({ ...file, bands: undefined }), run, 900).query.bands).toBeUndefined();
  for (const bands of [4, 41, 7.5, "15"]) expect(() => restore(JSON.stringify({ ...file, bands }), run, 900)).toThrow(/bands/);
  expect(() => restore(JSON.stringify({ ...file, second: { ...file.second, layers: { ...file.second!.layers, bands: 0 } } }), run, 900)).toThrow(/linked layers/);
});

it("restores a linked scene with its layout, area and camera within four views", () => {
  const source = {...run,extent:[-10,10,-10,10] as [number,number,number,number]};
  const layout = saveLayout(addTile(workspace(2),"scene"));
  const saved = settings(source,{...q,mode:"linked",scene:true,sceneBox:[-5,5,-4,4],
    second:{field:"w",k:1}},view,camera,undefined,layout);
  const result = restore(JSON.stringify(saved),source,900);
  expect(result.query).toMatchObject({mode:"linked",scene:true,second:saved.second,sceneBox:saved.sceneBox});
  expect(result.layout).toEqual(layout);
  expect(result.camera).toEqual(camera);
  for (const bad of [{scene:"yes"},{camera:null},{layout:undefined,extra:[saved.second,saved.second]}])
    expect(()=>restore(JSON.stringify({...saved,...bad}),source,900)).toThrow();
});

it("steps both linked maps and each separate surface to the same playback output", () => {
  const first = {...q,t:0,mode:"linked" as const,scene:true,second:{field:"w",k:0},
    surfaces:[5,10].map(iso=>({field:"w",iso,color:"#0088aa",opacity:.8})),
    overlays:[{field:"w",k:0,hidden:false,opacity:.4}],arrows:"ground",
    contours:[{field:"w",k:0,levels:"1"}]};
  const t=playStep(first,first,run.times.length,"stop");
  if (typeof t!=="number") throw Error("Playback failed to advance");
  const next={...first,t};
  expect(panelTime(panels(next)[0],t,run.times.length)).toBe(1);
  const params=(query:Parameters<typeof mapUrl>[0])=>new URL(mapUrl(query),"http://localhost").searchParams;
  expect(params(next).get("t")).toBe("1");
  expect(params(next).has("iso_field")).toBe(false);
  const meshes=sceneQueries(next);
  expect(meshes.map(m=>params(m).get("iso"))).toEqual(["5","10"]);
  for (const mesh of meshes) {
    expect(mesh).toMatchObject({mode:"scene",t:1,contour:"",fill:"",maxpix:1});
    expect(mesh.overlays).toBeUndefined();
    expect(params(mesh).has("contours")).toBe(false);
  }
  expect(meshes[0].arrows).toBe("ground");
  expect(meshes[1].arrows).toBeUndefined();
  expect(sceneQueries({...next,scene:false})).toEqual([]);
});

it("opens with v2 surfaces and sends the saved floor once per scene", () => {
  const source={...run,refl:"dbz",contour:"w",fields:[...run.fields,{...run.fields[0],name:"dbz"}]};
  const defaults=sceneDefaults(source);
  expect(defaults.surfaces).toEqual([
    {field:"dbz",iso:30,color:"#7dd3fc",opacity:.22},
    {field:"w",iso:10,color:"#f97316",opacity:.85},
  ]);
  const saved=settings(source,{...q,...defaults},view,camera);
  const restored=restore(JSON.stringify(saved),source,900).query;
  expect(restored.floor).toBe("dbz");
  expect(sceneQueries({...restored,scene:true}).map(m=>
    new URL(mapUrl(m),"http://localhost").searchParams.get("floor"))).toEqual(["dbz",null]);
  expect(sceneDefaults({...run,contour:"w"}).surfaces).toEqual(defaults.surfaces.slice(1));
});

it("restores the promoted map, its screen position and the previous leader's output",()=>{
  const next=makeLeader({...q,mode:"linked",second:{field:"w",k:1,hold:0}},workspace(2),1,2);
  if(typeof next==="string") throw Error(next);
  const saved=settings(run,next.q,view,undefined,undefined,saveLayout(next.w));
  const restored=restore(JSON.stringify(saved),run,900);
  expect(restored.query).toMatchObject({t:0,fk:1,second:{k:0,dt:1,layers:{contour:"w"}}});
  expect(restored.layout?.order).toEqual([1,0]);
});

it("saves independent linked folders and sends only the requested map's path",()=>{
  const folder="/runs/member 2 & control";
  const saved=settings(run,{...q,mode:"linked",second:{field:"w",k:0,folder},
    extra:[{field:"w",k:1,folder:"/runs/member3",hold:0}]},view);
  const restored=restore(JSON.stringify(saved),run,900).query;
  expect(panels(restored).map(p=>p.folder)).toEqual([folder,"/runs/member3"]);
  expect(mapUrl(restored)).not.toContain("panel_folder");
  const url=new URL(mapUrl({...q,mode:"map",panelFolder:folder}),"http://localhost");
  expect(url.searchParams.get("panel_folder")).toBe(folder);
  expect(makeLeader(restored,workspace(3),1,2)).toMatch(/open run/);
  for(const bad of [false,23," "])
    expect(()=>restore(JSON.stringify({...saved,second:{...saved.second,folder:bad}}),run,900)).toThrow(/dataset/);
});

it("restores secondary groups and rejects inconsistent shared outputs or windows",()=>{
  const second={field:"w",k:0,timeGroup:"B" as const,hold:0,extentGroup:"B" as const,view:[1,2,3,4] as [number,number,number,number],selectionGroup:"B" as const};
  const file=settings(run,{...q,mode:"linked",second,extra:[second]},view);
  expect(restore(JSON.stringify(file),run,900).query.second).toMatchObject(second);
  for(const bad of [{hold:1},{view:[0,2,3,4]},{selectionGroup:"C"}])
    expect(()=>restore(JSON.stringify({...file,extra:[{...second,...bad}]}),run,900)).toThrow(/group/);
});

it("persists linked event times in seconds and preserves zero tolerance",()=>{
  const second={field:"w",k:0,folder:"/other",panelEvents:[600,120] as [number,number],panelTolerance:0};
  const saved=settings(run,{...q,mode:"linked",second},view);
  const restored=restore(JSON.stringify(saved),run,900).query;
  expect(restored.second).toMatchObject(second);
  const url=new URL(mapUrl({...q,...second,panelFolder:second.folder}),"http://localhost");
  expect(url.searchParams.getAll("panel_events")).toEqual(["600","120"]);
  expect(url.searchParams.get("panel_tolerance")).toBe("0");
  expect(mapUrl(restored)).not.toContain("panel_events");
  expect(panelTiming({time:130,panel_target:125,panel_events:[600,120]})).toBe("Event 10 s · +5 s from target");
  for(const bad of [{panelEvents:[1,2]},{panelEvents:[600]},{panelTolerance:-1},{folder:undefined}])
    expect(()=>restore(JSON.stringify({...saved,second:{...second,...bad}}),run,900)).toThrow(/matching/);
});

it("saves independent map and scene wind keys and rejects invalid speeds",()=>{
  const source={...run,scene_layers:true,wind_frames:["ground"]};
  const wind={frame:"ground",style:"arrows" as const,k:0,ref:12.5};
  const saved=settings(source,{...q,wind,arrows:"ground",arrowRef:25},view,camera);
  const restored=restore(JSON.stringify(saved),source,900).query;
  expect(restored).toMatchObject({wind,arrowRef:25});
  expect(mapUrl(sceneQueries({...restored,scene:true})[0])).toContain("arrow_ref=25");
  expect(()=>restore(JSON.stringify({...saved,wind:{...wind,ref:0}}),source,900)).toThrow(/wind/);
  expect(()=>restore(JSON.stringify({...saved,arrowRef:-1}),source,900)).toThrow(/wind/);
});

it("restores additional section lines and rejects invalid or excessive cuts",()=>{
  const saved=settings(run,{...q,line:[0,1,2,3],section:"w",cuts:[[2,2,1,1]]},view,camera);
  expect(restore(JSON.stringify(saved),run,900).query.cuts).toEqual([[2,2,1,1]]);
  for(const cuts of [[[1,1,1,1]],[[0,0,null,1]],Array(4).fill([1,1,2,2])])
    expect(()=>restore(JSON.stringify({...saved,cuts}),run,900)).toThrow(/transects/);
});

it("restores vector settings and the 3D resolution, and rejects unavailable ones",()=>{
  const source={...run,wind_frames:["ground"],vectors:[{key:"wind",label:"Wind",units:"m/s"},{key:"hvort",label:"Horizontal vorticity",units:"1/s"}]};
  const wind={frame:"ground",style:"arrows" as const,k:0,vector:"hvort",ref:.002,color:"#ff0000",density:1.5};
  const saved=settings(source,{...q,wind,res:3},view,camera);
  expect(restore(JSON.stringify(saved),source,900).query).toMatchObject({wind,res:3});
  for(const bad of [{vector:"bgen"},{style:"barbs"},{color:"red"},{density:9},{ref:0}])
    expect(()=>restore(JSON.stringify({...saved,wind:{...wind,...bad}}),source,900)).toThrow(/wind/);
  expect(()=>restore(JSON.stringify({...saved,res:0}),source,900)).toThrow(/resolution/);
});
