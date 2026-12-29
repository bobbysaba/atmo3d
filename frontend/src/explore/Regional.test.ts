import {createElement} from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {TimeHeight,edges} from "./TimeHeight";
import {expect,it} from "vitest";
import {bandPath,profileCsv,pairCsv,parseRegions,seriesCsv} from "./Regional";

it("restores named rectangles only within the grid",()=>{
  const saved=[{name:"Inflow",box:[-1,2,0,3]}];
  const raw=JSON.stringify(saved);
  expect(parseRegions(raw,[-1,2,-3,3])).toEqual(saved);
  expect(()=>parseRegions(raw,[0,2,-3,3])).toThrow();
  saved[0].box=[0,0,1,2];
  expect(()=>parseRegions(JSON.stringify(saved),[-1,2,-3,3])).toThrow();
});

it("leaves gaps in ensemble shading at missing or masked times",()=>{
  const path=bandPath([1,2,null,4,5],[3,4,null,6,7],i=>i*10,v=>v);
  expect(path).toBe("M0 1 L10 2 L10 4 L0 3 Z M30 4 L40 5 L40 7 L30 6 Z");
  expect(bandPath([],[],i=>i,v=>v)).toBe("");
});

it("exports member observations below coverage and preserves missing matches",()=>{
  const csv=seriesCsv([10,30],"mean",[null,null],{paths:['a,"b"'],members:[[4,null]],
    counts:[1,0],low:[],high:[],event:1,matches:[["00:10",null]]});
  const rows=csv.split("\r\n");
  expect(rows[0]).toContain('"value · a,""b"""');
  expect(rows[1]).toBe('10,-20,1,,,,"00:10",4');
  expect(rows[2]).toBe('30,0,0,,,,"",');
});

it("keeps raw paired values when change is unavailable",()=>{
  const run={times:[10,30],path:"A"} as import("../shared/api").RunInfo;
  const csv=pairCsv(run,"max",[null,null],{a:[4,5],b:[null,0],path:"B",operation:"%",
    matches:[null,"00:10"],event:1});
  expect(csv.split("\r\n").slice(1)).toEqual(['10,-20,4,"",,','30,0,5,"00:10",0,',""]);
});

it("uses midpoint edges for uneven outputs and model heights",()=>{
  expect(edges([2,4,8])).toEqual([0,2/9,5/9,1]);
  expect(edges([6])).toEqual([0,1]);
});

it("keeps native heights and blank missing cells in single profiles",()=>{
  const run={times:[10,30],nk:2,z:[0.1,0.5]} as import("../shared/api").RunInfo;
  expect(profileCsv(run,"mean",[4,null,5,6]).split("\r\n").slice(1)).toEqual([
    "10,0,0.1,4","10,1,0.5,","30,0,0.1,5","30,1,0.5,6",""]);
});

it("exports paired profiles in time then level order",()=>{
  const run={times:[10,30],path:"A",nk:2,z:[0.1,0.5]} as import("../shared/api").RunInfo;
  const csv=pairCsv(run,"max",[null,null,2,3],{profile:true,a:[4,5,6,8],b:[null,null,4,5],
    path:"B",operation:"A − B",matches:[null,"00:10"],event:1});
  expect(csv.split("\r\n").slice(1,5)).toEqual([
    '0,0.1,10,-20,4,"",,','1,0.5,10,-20,5,"",,','0,0.1,30,0,6,"00:10",4,2','1,0.5,30,0,8,"00:10",5,3']);
});

it("shows isolated native levels without drawing through a missing level",()=>{
  const run={times:[0],time_labels:["Start"],nk:3,z:[0,1,3]} as import("../shared/api").RunInfo;
  const html=renderToStaticMarkup(createElement(TimeHeight,{run,t:0,a:[1,null,2]}));
  expect(html.match(/<circle/g)).toHaveLength(2);
  expect(html).toContain("2/3");
  expect(html).not.toContain("NaN");
});

import {singleCsv,distributionCsv} from "./Regional";

it("keeps gaps, escaped labels and raw distribution arrays in downloads",()=>{
  expect(singleCsv([5,9],'A, "B"',[0,null])).toBe('model_seconds,"A, ""B"""\r\n5,0\r\n9,\r\n');
  const csv=distributionCsv("w",{n:2,mean:3,std:1,lo:2,hi:4,span:[2,4],quartiles:[2,3,4],
    whiskers:[2,4],edges:[2,3,4],counts:[1,1],density:[.5,.5],cdf:[0,.5,1]});
  expect(csv).toContain('"w",edges,2,4');
  expect(csv).toContain('"w",cdf,1,0.5');
});
