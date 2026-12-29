import { expect, it } from "vitest";
import { mapLinks, partners, summary, type Links } from "./links";

it("lists exactly the maps a change reaches", () => {
  const l: Links = { time: { "0": "A", "1": "A", "2": "A" }, extent: { "0": "A", "2": "A" }, cursor: { "0": "A" },
    selection: { "0": "A", "1": "A", "2": "A" }, style: {} };
  expect(partners(l, "time", "1")).toEqual(["0", "2"]);
  expect(partners(l, "extent", "1")).toEqual([]);
  const name = (id: string) => "map " + (Number(id) + 1);
  expect(summary(l, "1", name)).toBe("Time: map 1, map 3 · Extent: independent · Cursor: independent · Selections: map 1, map 3 · Colour scales: independent");
  expect(summary(l, "0", name)).toMatch(/Cursor: no other map/);
});

it("keeps cursor groups separate from compatible scale edits",()=>{
  const p={field:"w",k:0};
  const items=[p,{...p,cursor:"B" as const,scaleGroup:"A" as const},{...p,cursor:"B" as const}, {...p,cursor:false as const,scaleGroup:"A" as const}];
  const links=mapLinks(items,i=>({field:"w",units:i===3?"kt":"m/s"}));
  expect(partners(links,"cursor","1")).toEqual(["2"]);
  expect(partners(links,"cursor","0")).toEqual([]);
  expect(partners(links,"style","1")).toEqual(["0"]);
  expect(partners(links,"style","0")).toEqual(["1"]);
});

it("summarizes time, extent and selection groups independently",()=>{
  const p={field:"w",k:0};
  const links=mapLinks([p,{...p,timeGroup:"B",hold:0,selectionGroup:"B"},
    {...p,timeGroup:"B",hold:0,extentGroup:"B",view:[0,1,0,1]},
    {...p,hold:0,extentGroup:"B",view:[0,1,0,1],selectionGroup:"B"}],()=>undefined);
  expect(partners(links,"time","1")).toEqual(["2"]);
  expect(partners(links,"extent","2")).toEqual(["3"]);
  expect(partners(links,"selection","1")).toEqual(["3"]);
  expect(partners(links,"selection","0")).toEqual(["2"]);
});
