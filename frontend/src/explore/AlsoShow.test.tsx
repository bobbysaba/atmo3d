import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { CONTOUR_STYLE, windList, type MapQuery, type RunInfo, type Wind } from "../shared/api";
import { AlsoShow, copyTo, type Copied, type Target } from "./AlsoShow";
import { surfaces } from "../shared/Layers";
import { contourList, panelQuery } from "./workspace";

const field=(name:string)=>({name,label:name,group:"",units:"",ndim:3});
const run={nk:5,scene_layers:true,wind_frames:["ground"],vectors:[{key:"wind"},{key:"hvort"},{key:"baro"}],
  fields:["dbz","w","xvort","yvort"].map(field)} as unknown as RunInfo;
const context={run,frames:["ground","storm"],sectionDraft:false};
const layers={contour:"",ck:0,levels:"auto"};
// Map 2 has layers of its own; map 3 has none, so it shows map 1's vectors.
const q:MapQuery={mode:"linked",t:0,fill:"dbz",fk:2,contour:"",ck:0,levels:"auto",maxpix:900,scene:true,line:[0,0,1,1],section:"dbz",
  second:{field:"w",k:3,layers},extra:[{field:"dbz",k:"max"}]};
const w={field:"w",k:1,levels:"5,10",style:{...CONTOUR_STYLE,color:"#facc15"}};
const wind:Wind={frame:"ground",k:1,style:"barbs",ref:30};
const copy=(from:MapQuery,to:Target,layer:Copied,more={})=>{
  const result=copyTo(from,to,layer,{...context,...more});
  if("no" in result) throw new Error(JSON.stringify(result));
  return result;
};

it("copies a contour to the chosen map only, and updates that copy the next time",()=>{
  const once=copy(q,1,{contour:w,others:[]}).q;
  expect(contourList(panelQuery(once,1))).toEqual([w]);
  expect([0,2].map(i=>contourList(panelQuery(once,i)))).toEqual([[],[]]);
  expect(copyTo(once,1,{contour:w,others:[]},context)).toMatchObject({shown:true});
  const edited={...w,levels:"20"}, again=copy(once,1,{contour:edited,others:[]});
  expect(again.note).toBe("updates its w contour");
  expect(contourList(panelQuery(again.q,1))).toEqual([edited]);
  // Two contours of one field in the source stay two.
  expect(contourList(panelQuery(copy(once,1,{contour:edited,others:[w]}).q,1))).toEqual([w,edited]);
});

it("leaves the 3D surfaces as they are when map 1 gains its first contour",()=>{
  const next=copy(q,0,{contour:w,others:[]}).q;
  expect(contourList(next)).toEqual([w]);
  expect(surfaces(next)).toEqual(surfaces(q));
  expect(next.second).toEqual(q.second);
});

it("puts vectors on map 1 without them appearing on maps not chosen",()=>{
  const next=copy(q,0,{wind,others:[]}).q;
  expect([0,1,2].map(i=>windList(panelQuery(next,i)).length)).toEqual([1,0,0]);
  expect(copyTo({...q,wind},2,{wind,others:[]},context)).toMatchObject({shown:true}); // (shown there through map 1)
});

it("translates to and from the section, whose layers have no level",()=>{
  const cut=copy(copy(q,"section",{contour:w,others:[]}).q,"section",{wind,others:[]}).q.sectionStyle;
  expect(cut).toEqual({contours:[{field:"w",levels:"5,10",color:"#facc15"}],vectors:{across:28,vector:"wind",frame:"ground",ref:30}});
  const {k:_,...free}=wind;
  expect(windList(panelQuery(copy(q,1,{wind:free,others:[]}).q,1))[0].k).toBe(3);
  expect(windList(panelQuery(copy(q,2,{wind:free,others:[]}).q,2))[0].k).toBe(0); // (no vectors at a column maximum)
  expect(copy(q,"scene",{wind,others:[]}).q).toMatchObject({arrows:"ground",arrowRef:30});
});

it("takes the layer away again, and only there",()=>{
  for(const [to,layer] of [[1,{contour:w,others:[]}],["section",{contour:w,others:[]}],[1,{wind,others:[]}],
    ["section",{wind,others:[]}],["scene",{wind,others:[]}]] as [Target,Copied][]) {
    const there=copy(q,to,layer), off=copy(there.q,to,layer);
    expect([there.shown??false,off.shown]).toEqual([false,true]);
    expect(copy(off.q,to,layer).shown??false).toBe(false);
  }
  const everywhere={...q,wind}, off=copy(everywhere,2,{wind,others:[]}).q; // (map 3 shows map 1's)
  expect([0,2].map(i=>windList(panelQuery(off,i)))).toEqual([[wind],[]]);
  const both=copy(copy(q,1,{contour:w,others:[]}).q,1,{contour:{...w,k:3},others:[w]}).q;
  expect(contourList(panelQuery(copy(both,1,{contour:w,others:[]}).q,1))).toEqual([{...w,k:3}]);
});

it("says why a view cannot take a layer",()=>{
  const no=(from:MapQuery,to:Target,layer:Copied,more={})=>copyTo(from,to,layer,{...context,...more});
  const five=Array.from({length:5},(_,k)=>({field:"dbz",k,levels:"5"}));
  expect(no({...q,second:{...q.second!,layers:{...layers,contour:"dbz",levels:"5",contours:five.slice(1)}}},1,{contour:w,others:[]})).toEqual({no:"has 5 contours already"});
  for(const [to,layer,more] of [["scene",{contour:w,others:[]}],["scene",{wind:{...wind,vector:"hvort"},others:[]}],
    ["section",{wind:{...wind,vector:"baro"},others:[]}],["section",{wind:{...wind,frame:"storm"},others:[]}],
    ["section",{contour:w,others:[]},{sectionDraft:true}],[1,{contour:{...w,levels:"x"},others:[]}],
    [1,{wind:{...wind,ref:-1},others:[]}]] as [Target,Copied,object?][])
    expect(no(q,to,layer,more)).toHaveProperty("no");
});

it("lists the other open views with none chosen, and nothing when there are none",()=>{
  const html=(q:MapQuery)=>renderToStaticMarkup(<AlsoShow q={q} from={0} layer={{wind,others:[]}} apply={()=>{}} {...context}/>);
  const shown=html(q);
  for(const name of ["Map 2","Map 3","Cross-section","3D"]) expect(shown).toContain(name);
  expect(shown).not.toContain("Map 1");
  expect(shown).not.toContain("checked");
  expect(html({...q,arrows:"ground",arrowRef:30}).match(/checked/g)).toHaveLength(1);
  expect(html({...q,mode:"map",second:undefined,extra:undefined,scene:false,line:undefined})).toBe("");
});
