import {expect,it,vi,afterEach} from "vitest";
import {validateInvestigation,reopen} from "./investigation";
import type {RunInfo,MapQuery} from "../shared/api";

const run:RunInfo={version:1,times:[0,60],source:"A",extent:[0,10,0,10],capabilities:{soundings:true},
  name:"A",path:"A",model:"demo",nk:1,time_labels:["0","60"],tools:[],fields:[],fill:"w",contour:"",timing:false};
const state={times:[0,60],samples:[{x:2,y:3,t:1}],soundings:true,charts:[{id:0,title:"w",values:[1,null]}]};
afterEach(()=>vi.unstubAllGlobals());

it("rejects changed time axes, invalid boxes and corrupt chart values",()=>{
  expect(()=>validateInvestigation(state,run)).not.toThrow();
  expect(()=>validateInvestigation({...state,regionGroup:"B",samples:[{...state.samples[0],group:"B"}]},run)).not.toThrow();
  expect(()=>validateInvestigation({...state,regionGroup:JSON.parse('"C"')},run)).toThrow(/region/);
  expect(()=>validateInvestigation({...state,times:[0,40]},run)).toThrow();
  expect(()=>validateInvestigation({...state,region:[3,1,2,4]},run)).toThrow();
  expect(()=>validateInvestigation({...state,charts:[{id:1,title:"w",values:[Infinity]}]},run)).toThrow();
});

it("uses current reference and ensemble IDs including a section difference",async()=>{
  const ref={...run,path:"B",source:"new"};
  const mock=vi.fn().mockResolvedValueOnce(Response.json({paths:["B"]})).mockResolvedValueOnce(Response.json(ref))
    .mockResolvedValueOnce(Response.json({paths:["B"]})).mockResolvedValueOnce(Response.json({id:"members",labels:[["0","60"]]}));
  vi.stubGlobal("fetch",mock);
  const signal=new AbortController().signal;
  const q={sectionStyle:{minus:{source:"old"}}} as MapQuery;
  await reopen({...state,comparison:{run:{...ref,source:"old"},percent:true}},run,q,signal);
  expect(q.comparison?.run.source).toBe("new");
  expect(q.sectionStyle?.minus?.source).toBe("new");
  const live={...state,comparison:{run:ref,alignment:"same",percent:true}};
  const reused={} as MapQuery;
  await reopen(live,run,reused,signal,{...q,comparison:live.comparison});
  expect(reused.comparison?.alignment).toBe("same");
  expect(mock).toHaveBeenCalledTimes(2);
  const group={} as MapQuery;
  await reopen({...state,ensemble:{id:"old",folders:["B"],labels:[["0","60"]],stat:"mean",
    minimum:1,threshold:0,above:true,percentile:90}},run,group,signal);
  expect(group.ensemble?.id).toBe("members");
});

it("validates restored map presentation and time-specific labels",()=>{
  const label={text:"Gust front",x:2,y:4,t:0,group:"B" as const};
  const saved={...state,samples:[],charts:[],labels:[label],dockedLegends:true,separateLegends:false};
  expect(()=>validateInvestigation(saved,run)).not.toThrow();
  for(const change of [{x:11},{t:2},{text:" "},{text:"x".repeat(101)}])
    expect(()=>validateInvestigation({...saved,labels:[{...label,...change}]},run)).toThrow(/labels/);
  expect(()=>validateInvestigation({...saved,times:[10,60]},run)).toThrow(/times/);
});

it("restores 3D picks only for valid parcel IDs and streamline seeds",async()=>{
  const signal=new AbortController().signal;
  const q={scene:true,parcels:{sets:[{ids:[0,7]}]},stream:{frame:"ground"}} as MapQuery;
  const saved={...state,parcelCard:{ids:[null,0,7],field:"w"},
    streamCard:{field:"_speed",pins:[{seed:[1,2,3] as [number,number,number],color:"#52deff"}]}};
  await expect(reopen(saved,run,q,signal)).resolves.toBeUndefined();
  await expect(reopen({...saved,parcelCard:{ids:[9],field:"w"}},run,q,signal)).rejects.toThrow(/parcel card/);
  await expect(reopen({...saved,streamCard:{...saved.streamCard,pick:[1,NaN,2]}},run,q,signal)).rejects.toThrow(/streamline card/);
});

it("accepts saved sampling modes only when supported",()=>{
  const saved=(mode:"live"|"storm")=>({...state,samples:[{...state.samples[0],mode}]});
  expect(()=>validateInvestigation(saved("live"),run)).not.toThrow();
  expect(()=>validateInvestigation(saved("storm"),{...run,track_metrics:{w:"w"}})).not.toThrow();
  expect(()=>validateInvestigation(saved("storm"),run)).toThrow();
  expect(()=>validateInvestigation(saved(JSON.parse('"unknown"')),run)).toThrow();
});
