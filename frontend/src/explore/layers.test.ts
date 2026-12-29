import { memberTrack } from "./Tracking";
import { expect, it } from "vitest";
import { barbs, velocity } from "../shared/wind";
import { aligned, composite } from "../shared/map";
import { percentiles, withEnd } from "../shared/Scale";
import { ensembleUrl, knownTracked, mapUrl, usesMotion, type MapData } from "../shared/api";

it("uses physical distances on stretched wind grids", () => {
  const d = {xc:Float32Array.of(0,1,5),yc:Float32Array.of(0,4),
    u:Float32Array.of(0,1,5,0,1,5),v:Float32Array.of(0,0,0,4,4,4)} as MapData;
  expect(velocity(d,2,3)).toEqual([2,3]);
  expect(velocity(d,6,3)).toBeUndefined();
  expect(barbs(65*1852/3600)).toEqual({flags:1,full:1,half:1});
});

it("composites above the base without covering it with missing values", () => {
  const base = Uint32Array.of(0xff000000,0xff000000);
  composite(base,Uint32Array.of(0xffffffff,0),.5);
  expect([...base]).toEqual([0xff808080,0xff000000]);
});

it("excludes nonfinite samples and refuses collapsed ranges", () => {
  expect(percentiles(Float32Array.of(NaN,100,0,Infinity))).toEqual([2,98]);
  expect(percentiles(Float32Array.of(2,2))).toBeUndefined();
});

it("does not overwrite the contour when selecting an independent surface", () => {
  const url = mapUrl({mode:"scene",t:1,fill:"dbz",fk:0,ck:2,contour:"w",levels:"5",maxpix:900,
    surfaces:[{field:"zvort",iso:.1,color:"#abcdef",opacity:.5}]});
  expect(url).toContain("iso_field=zvort");
  expect(url).toContain("contour=w");
});

it("rejects equal-sized overlay grids with different physical faces", () => {
  const grid = {xc:Float32Array.of(1),yc:Float32Array.of(1),
    xf:Float32Array.of(0,2),yf:Float32Array.of(0,2)} as MapData;
  expect(aligned(grid,grid)).toBe(true);
  expect(aligned(grid,{...grid,xf:Float32Array.of(0,3)})).toBe(false);
});

it("suppresses only track-dependent winds during a gap and accepts stationary motion", () => {
  const q = {mode:"scene" as const,t:1,fill:"dbz",fk:0,ck:2,contour:"w",levels:"5",maxpix:900,
    wind:{style:"arrows" as const,frame:"storm",k:2},arrows:"ground",stream:{frame:"storm",n:4,z:1}};
  const gap=mapUrl(q);
  expect(gap).toContain("arrows=ground");
  expect(gap).not.toMatch(/wind=|stream=|storm_u=/);
  const resumed=mapUrl({...q,motion:[0,0]});
  expect(resumed).toContain("wind=storm");
  expect(resumed).toContain("stream=");
  expect(resumed).toContain("storm_u=0&storm_v=0");
});

it("sends the tracked motion for a field that needs one", () => {
  const q={t:1,fill:"srv",fk:0,ck:0,contour:"",levels:"",maxpix:900,motion:[3,4] as [number,number]};
  expect(mapUrl(q)).not.toContain("storm_u");
  knownTracked([{name:"srv",group:"",label:"",units:"",ndim:3,tracked:true}]);
  expect(mapUrl(q)).toContain("storm_u=3&storm_v=4");
  expect(mapUrl({...q,fill:"vel"})).not.toContain("storm_u");
  expect(usesMotion({...q,fill:"vel",overlays:[{field:"z",k:0,opacity:1,mask:{field:"srv"}} as never]})).toBe(true);
  knownTracked([]);
});

it("distinguishes fixed output zero from matched comparison times", () => {
  const run = {source:"other"} as import("../shared/api").RunInfo;
  const q = {t:7,fill:"w",fk:0,ck:0,contour:"",levels:"",maxpix:900};
  const fixed = mapUrl({...q,comparison:{run,t:0,percent:true}});
  expect(fixed).toContain("reference_id=other");
  expect(fixed).toContain("reference_t=0");
  expect(fixed).toContain("percent=true");
  expect(fixed).not.toContain("triptych");
  const three=new URL(mapUrl({...q,comparison:{run,t:0,percent:false,triptych:true,
    shared:[-2,8],colors:"plasma"},bounds:[-5,5]}),"http://localhost").searchParams;
  expect(three.get("triptych")).toBe("true");
  expect(three.get("shared_low")).toBe("-2");
  expect(three.get("shared_high")).toBe("8");
  expect(three.get("shared_cmap")).toBe("plasma");
  expect(three.get("low")).toBe("-5");
  expect(mapUrl({...q,comparison:{run,percent:false}})).not.toContain("reference_t");
  expect(mapUrl(q)).not.toContain("reference_id");
});

it("requests pointwise probability by selection ID without sending member paths", () => {
  const ensemble = {id:"group",folders:["private"],stat:"prob",above:false,threshold:-2,minimum:2,percentile:90};
  const url = mapUrl({t:1,fill:"w",fk:0,ck:0,contour:"",levels:"",maxpix:900,ensemble});
  expect(url).toContain("ensemble_id=group");
  expect(url).toContain("threshold=-2");
  expect(url).toContain("above=false");
  expect(url).toContain("minimum=2");
  expect(url).not.toContain("private");
});

it("sends only the selected probability window", () => {
  const ensemble = {id:"g",folders:["b"],stat:"prob",above:true,threshold:5,minimum:1,percentile:90,
    radius:2,minutes:15,box:[0,1,2,3] as [number,number,number,number]};
  const q = {t:2,fill:"w",fk:0,ck:0,contour:"",levels:"",maxpix:900};
  const circle = mapUrl({...q,ensemble:{...ensemble,spatial:"circle"}});
  expect(circle).toContain("past_minutes=15");
  expect(circle).toContain("radius_km=2");
  expect(circle).not.toContain("region_box");
  const area = mapUrl({...q,ensemble:{...ensemble,spatial:"region"}});
  expect(decodeURIComponent(area)).toContain("region_box=0,1,2,3");
  expect(area).not.toContain("radius_km");
  expect(mapUrl({...q,ensemble:{...ensemble,stat:"mean"}})).not.toContain("past_minutes");
});

it("keeps the applied member diagnostic separate from the probability area", () => {
  const rule=JSON.stringify({field:"w",level:1,box:[1,2,3,4],op:"ge",cutoff:5});
  const ensemble={id:"g",folders:["b"],stat:"mean",above:true,threshold:5,minimum:1,percentile:90,
    subset:{rule,title:"local label"}};
  const url=mapUrl({t:1,fill:"dbz",fk:0,ck:0,contour:"",levels:"",maxpix:900,ensemble});
  const params=new URLSearchParams(url.split("?")[1]);
  expect(params.get("subset")).toBe(rule);
  expect(params.has("region_box")).toBe(false);
});

it("imports only the active saved storm and requests aligned coverage by ID", () => {
  const fixes={0:{x:3,y:4,source:"manual"}};
  const saved={atmo3d_explore:1,path:"member",model:"cm1",storms:{times:[60],active:1,tracks:[{},fixes]}};
  expect(memberTrack(JSON.stringify(saved))).toEqual({path:"member",model:"cm1",times:[60],fixes});
  expect(()=>memberTrack(JSON.stringify({...saved,storms:{...saved.storms,active:0}}))).toThrow();
  const ensemble={id:"g",folders:["b"],stat:"mean",above:true,threshold:5,minimum:1,percentile:90,
    alignment:"aligned",minimumPercent:51};
  const url=mapUrl({t:1,fill:"w",fk:0,ck:0,contour:"",levels:"",maxpix:900,ensemble});
  expect(url).toContain("alignment_id=aligned");
  expect(url).toContain("minimum_percent=51");
  expect(url).not.toContain("fixes");
});

it("keeps event anchors in member order independently of spatial alignment",()=>{
  const q={t:3,fill:"w",fk:0,ck:0,contour:"",levels:"",maxpix:900};
  const ensemble={id:"g",folders:["b","c"],stat:"mean",above:true,threshold:5,minimum:1,
    percentile:90,alignment:"tracks",events:[2,0,2]};
  const url=new URLSearchParams(mapUrl({...q,ensemble}).split("?")[1]);
  expect(url.getAll("events")).toEqual(["2","0","2"]);
  expect(url.get("alignment_id")).toBe("tracks");
  const comparison={run:{source:"b"} as import("../shared/api").RunInfo,percent:false,alignment:"pair",events:[0,3]};
  const pair=new URLSearchParams(mapUrl({...q,comparison}).split("?")[1]);
  expect(pair.getAll("events")).toEqual(["0","3"]);
  expect(pair.has("reference_t")).toBe(false);
  expect(pair.get("alignment_id")).toBe("pair");
});

it("exports the ensemble fill independently of the viewport and secondary layers",()=>{
  const ensemble={id:"g",folders:["b"],stat:"mean",above:true,threshold:5,minimum:1,percentile:90,events:[2,0]};
  const url=ensembleUrl({t:3,fill:"w",fk:1,ck:2,contour:"dbz",levels:"5",maxpix:900,
    view:[1,2,3,4],mode:"scene",ensemble},"source");
  const p=new URLSearchParams(url.split("?")[1]);
  expect(p.get("netcdf")).toBe("true");
  expect(p.get("contour")).toBe("");
  expect(p.has("view")).toBe(false);
  expect(p.getAll("events")).toEqual(["2","0"]);
});

import {createElement} from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {Layers,SurfaceEditor,duplicateFill,moveFill,overlayLabel} from "../shared/Layers";
import {sampleCount} from "./Analysis";

it("duplicates and reorders fills while retaining source visibility and scale",()=>{
  const original={field:"w",k:2,opacity:.3,hidden:true,cmap:"plasma"};
  const stack=duplicateFill([original],original,1);
  expect(stack[1]).toEqual({...original,hidden:false});
  expect(moveFill(stack,1,0)).toEqual([stack[1],original]);
  expect(stack[0].hidden).toBe(true);
});

it("blends translucent fills over the navy map background",()=>{
  const base=Uint32Array.of(0);
  composite(base,Uint32Array.of(0xffffffff),.5);
  expect([...new Uint8Array(base.buffer)]).toEqual([136,142,149,255]);
});

it("counts inclusive swath outputs without inventing a final sample",()=>{
  expect(sampleCount(2,9,3)).toBe(3);
  expect(sampleCount(2,2,1)).toBe(1);
  expect(sampleCount(9,2,1)).toBe(0);
  expect(sampleCount(0,3,0)).toBe(0);
});

it("moves and removes the edited copy without changing an identical source field",()=>{
  const source={field:"dbz",k:0,opacity:1,hidden:false};
  const stack=duplicateFill([source],source,1);
  expect(stack[1]).not.toBe(source);
  stack[1].k=2;
  stack[1].opacity=.4;
  const moved=moveFill(stack,1,0);
  expect(moved[0]).toBe(stack[1]);
  expect(moved.slice(1)).toEqual([{field:"dbz",k:0,opacity:1,hidden:false}]);
});

it("shows native levels, sweeps and 2D fills without inventing a height",()=>{
  const o={field:"dbz",k:1,opacity:.4,hidden:true};
  const field={name:"dbz",ndim:3,label:"Reflectivity",units:"dBZ",group:"Cloud"};
  expect(overlayLabel({fields:[field],z:[0,.25]},o)).toBe("dbz · 0.25 km · L1 · Hidden · 40%");
  expect(overlayLabel({fields:[field]},o)).toContain("Sweep 1");
  expect(overlayLabel({fields:[{...field,ndim:2}]},o)).toBe("dbz · 2D · Hidden · 40%");
});

it("uses the original overlay slots for range and Solo even after hidden duplicates",()=>{
  const source={field:"dbz",k:0,opacity:.6,hidden:true};
  const q={fill:"dbz",fk:0,contour:"",ck:0,levels:"",t:0,maxpix:900,overlays:duplicateFill([source],source,1)};
  const run={fields:[{name:"dbz",label:"Reflectivity",units:"dBZ",group:"Cloud",ndim:2}]} as import("../shared/api").RunInfo;
  const html=renderToStaticMarkup(createElement(Layers,{
    run,q,update:()=>{},range:i=>"range-"+i,preview:i=>"solo-"+i,
  }));
  expect(html).toContain("Fill 3 field: dbz");
  expect(html).toContain("range-5");
  expect(html).toContain("solo-5");
  expect(html).not.toMatch(/range-4|solo-4|model level|sweep/);
});

it("keeps surface edits in the draft until Update scene",()=>{
  const run={fields:[{name:"w",label:"Updraft",units:"m/s",ndim:3}]} as import("../shared/api").RunInfo;
  const q={contour:"w",sigma:0} as import("../shared/api").MapQuery;
  const html=renderToStaticMarkup(createElement(SurfaceEditor,{run,q,update:()=>{}}));
  expect(html).toContain("Threshold m/s");
  expect(html).toContain('type="button">+ Surface');
  expect(html).toContain("Update scene");
});

import {sameGeometry,sceneFields} from "../shared/Layers";
it("reuses geometry for material changes only",()=>{
  const surface={field:"w",iso:10,color:"#000000",opacity:1};
  const q={mode:"scene" as const,fill:"w",fk:0,contour:"w",ck:0,t:0,levels:"",maxpix:900,surfaces:[surface]};
  expect(sameGeometry(q,{...q,surfaces:[{...surface,color:"#ffffff",opacity:.2}]})).toBe(true);
  expect(sameGeometry(q,{...q,surfaces:[{...surface,iso:5}]})).toBe(false);
  expect(sameGeometry(q,{...q,t:1})).toBe(false);
});

it("reads each 3D surface, mask and volume field once per output",()=>{
  const surface={field:"w",iso:10,color:"#000000",opacity:1};
  const q={fill:"dbz",fk:0,contour:"w",ck:0,t:0,levels:"",maxpix:900};
  expect(sceneFields(q)).toBe("w");
  expect(sceneFields({...q, surfaces:[surface,{...surface,iso:20,
    mask:{field:"dbz",k:0,op:">",value:10}}],volume:{field:"qc",opacity:.5}})).toBe("w,dbz,qc");
});

it("changes one end of a colour range and refuses an empty, reversed or endless one",()=>{
  expect(withEnd([0,10],0,-5)).toEqual([-5,10]);
  expect(withEnd([0,10],1,20)).toEqual([0,20]);
  for(const bad of [0,-1,NaN,Infinity]) expect(withEnd([0,10],1,bad)).toBeUndefined();
});
