import { expect, it } from "vitest";
import type { MapQuery, RunInfo } from "../shared/api";
import { carryToDataset, refreshedQuery } from "./refresh";

const field=(name:string,ndim:number)=>({name,label:name,group:"",units:"",ndim});
const run={times:[0,60,120],nk:4,z:[.5,1,2,3],fields:[field("dbz",3),field("w",3),field("cref",2)]} as unknown as RunInfo;
const q={mode:"map",t:1,fill:"dbz",fk:3,contour:"w",ck:2,levels:"5",maxpix:900,
  comparison:{run,percent:false}} as unknown as MapQuery;

it("keeps the output on screen after a refresh, within the new levels, and ends comparisons",()=>{
  const next={...run,times:[0,60,120,180],nk:2} as RunInfo;
  expect(refreshedQuery(q,run,next,false)).toMatchObject({t:1,fk:1,ck:1,comparison:undefined});
  expect(refreshedQuery(q,run,next,true).t).toBe(3);  // (following the run: its last output)
  const shorter={...run,times:[0,120]} as RunInfo;    // (the shown output went: the nearest index)
  expect(refreshedQuery(q,run,shorter,false).t).toBe(1);
});

it("carries the fill and contour it also has to another dataset, at the nearest heights",()=>{
  const params=new URLSearchParams("t=5&fill=old");
  const next={...run,z:[1,2.9],nk:2,fields:[field("dbz",3)]} as unknown as RunInfo;
  carryToDataset(params,q,run,next,false);
  expect(params.get("t")).toBeNull();
  expect(params.get("fill")).toBe("dbz");
  expect(params.get("fk")).toBe("1");          // (3 km: nearest is 2.9)
  expect(params.get("contour")).toBeNull();    // (no w there)
  carryToDataset(params,q,run,next,true);
  expect([...params.keys()]).toEqual([]);
});
