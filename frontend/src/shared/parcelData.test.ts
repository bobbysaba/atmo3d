import {describe,expect,it} from "vitest";
import {parcelFrames,parcelSamples,pickParcel,highlightParcels,heights,displayOf,displayOnly,headLabel,held,mapProjector,merge,paths,pickHead,quartiles,series,setKey} from "./parcelData";

const h={times:[0,60,120],ids:[7,19],units:{z:"km"},arr:{
  x:Float32Array.of(0,1,2,3,4,NaN),y:Float32Array.of(1,1,2,2,3,NaN),
  z:Float32Array.of(1,2,3,4,5,NaN),joined:Float32Array.of(0,1,1,0),
}};

it("holds the preceding output in both directions",()=>{
  expect([0,60,120,90,59,-1].map(t=>held(h.times,t))).toEqual([0,1,2,1,0,-1]);
});
it("breaks periodic trails and never shows future positions",()=>{
  expect([...paths(h,1,-1).lines]).toEqual([1,1,2,3,2,4]);
  expect([...paths(h,2,0).lines]).toEqual([2,2,3,4,3,5]);
  expect([...paths(h,2,-1).heads]).toEqual([4,3,5]);
});
it("keeps individual identities and excludes missing observations from means",()=>{
  expect(series(h,"z",-1)).toEqual([1.5,3.5,5]);
  expect(series(h,"z",1)).toEqual([2,4,NaN]);
});

it("colors the held heads and trail midpoints by AGL when available",()=>{
  const agl={...h,units:{...h.units,z_agl:"m"},arr:{...h.arr,z_agl:Float32Array.of(0,500,800,2500,4000,NaN)}};
  expect([...paths(agl,1,-1).dots]).toEqual([1,3]);
  expect([...paths(agl,1,-1).trails]).toEqual([2]);
  expect([...paths(h,1,-1).dots]).toEqual([3,4]);
});

it("styles heads and history without changing sampled coordinates",()=>{
  const styled=paths(h,1,-1,0);
  expect([...styled.dots]).toEqual([0,0]);
  expect([...styled.trails]).toEqual([0]);
  expect(styled.lines).toEqual(paths(h,1,-1).lines);
});

it("interpolates quartiles over finite IDs and preserves empty times",()=>{
  const arr={z:Float32Array.of(3,1,NaN,5,Infinity,NaN)};
  expect(quartiles({...h,arr},"z")).toEqual([[1.5,5,NaN],[2,5,NaN],[2.5,5,NaN]]);
});

describe("set display, comparison and picking", () => {
  const h = (ids:number[], x0:number) => ({ ids, times:[0,60], units:{}, arr:{
    x:new Float32Array([x0,x0+1,x0,x0+1].slice(0,ids.length*2)), y:new Float32Array(ids.length*2), z:new Float32Array(ids.length*2).fill(1),
    joined:new Float32Array(ids.length*2).fill(1) } });
  it("checks a saved display and falls back to height", () => {
    expect(displayOf(undefined)).toEqual({color:"height"});
    expect(displayOf({display:{color:3,compare:true,hidden:"yes"}})).toEqual({color:3,compare:true});
    expect(displayOf({display:{color:99}})).toEqual({color:"height"});
    expect(setKey({time:60,ids:[3,1]})).toBe("60|3,1");
  });
  it("merges sets keeping each head's ID and set", () => {
    const a = paths(h([10],0) as never, 1, -1, 1), b = paths(h([20,21],5) as never, 1, -1, 4);
    const m = merge([{slot:0,paths:a},{slot:2,paths:b}])!;
    expect(Array.from(m.who!)).toEqual([10,20,21]);
    expect(Array.from(m.owner!)).toEqual([0,2,2]);
    expect(Array.from(m.dots)).toEqual([1,4,4]);
    expect(headLabel(m,1,["Set 1","Set 2","Set 3"])).toBe("Set 3 · ID 20");
    expect(merge([])).toBeUndefined();
  });
  it("picks the nearest head on screen within the radius", () => {
    const heads = new Float32Array([0,0,1, 10,0,1, 10.2,0,1]);
    const project = mapProjector({x0:0,x1:100,y0:-50,y1:50}, 100, 100);
    expect(pickHead(heads, project, 10.05, 50, 3)).toBe(1);
    expect(pickHead(heads, project, 50, 50, 3)).toBe(-1);
    expect(pickHead(heads, ()=>null, 0, 50)).toBe(-1);
  });
});

it("treats a restyle as display only", () => {
  const set = {name:"Set 1",ids:[1,2],time:60,matched:2};
  const q = {t:3,fill:"dbz",parcels:{sets:[set],active:0}};
  expect(displayOnly(q,{...q,parcels:{sets:[{...set,display:{color:2}}],active:0}})).toBe(true);
  expect(displayOnly(q,{...q,t:4,parcels:{sets:[{...set,display:{color:2}}],active:0}})).toBe(false);
  expect(displayOnly(q,{...q,parcels:{sets:[{...set,ids:[1]}],active:0}})).toBe(false);
  expect(displayOnly(q,q)).toBe(false);
});

it("picks merged trails without a current head and highlights only the scene copy",()=>{
  const g=merge([{slot:0,paths:paths(h,2,0)},{slot:2,paths:paths(h,2,1)}])!;
  const project=(x:number,y:number):[number,number]=>[x*30,y*30];
  expect(pickParcel(g,project,60,45)).toBe(19);
  expect(pickParcel(g,project,120,90)).toBe(7);
  expect(pickParcel(g,project,30,45)).toBeUndefined();
  expect(pickParcel(g,()=>null,60,45)).toBeUndefined();
  const lit=highlightParcels(g,[19,7]);
  expect([...lit.trails]).toEqual([heights.length+1,heights.length]);
  expect([...lit.dots]).toEqual([heights.length+1]);
  expect(g.trails[1]).toBeLessThan(heights.length);
});

it("holds the drawn parcel time while a step into another output loads",()=>{
  expect(parcelSamples({model:1,time:50},1,1,40)).toEqual({1:50});
  expect(parcelSamples({model:2,time:60},1,2,50)).toEqual({1:50,2:60}); // (forward, new output loading)
  expect(parcelSamples({model:0,time:20},1,0,30)).toEqual({1:30,0:20}); // (and back)
  expect(parcelSamples(undefined,1,2,50)).toEqual({1:50}); // (a model step)
  expect(parcelSamples(undefined,1,1,50)).toEqual({}); // (back on the output's own time)
});

it("shares parcel paths at the leader sample and respects held and offset map times",()=>{
  const frame=parcelFrames([-10,0,90,120],{1:60},h,(_,ti)=>ti<0?undefined:paths(h,ti,-1));
  expect(frame(1).ti).toBe(1);
  expect(frame(1).geometry).toBe(frame(1).geometry);
  expect(frame(0).geometry).toBeUndefined();
  expect(frame(2).ti).toBe(1);
  expect(frame(3).ti).toBe(2);
});
