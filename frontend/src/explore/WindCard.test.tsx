import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { mapUrl, windList, withWinds, type MapQuery, type RunInfo } from "../shared/api";
import { restore, settings } from "./explore";
import { contourStyleOnly, panelQuery, splitPanel, updatePanel } from "./workspace";
import { WindCards } from "../shared/Layers";

const run={nk:2,z:[.1,.5],wind_frames:["ground"],vectors:[{key:"wind",label:"Wind",units:"m/s"},
  {key:"hvort",label:"Horizontal vorticity",units:"1/s"}]} as unknown as RunInfo;
const html=(wind?:MapQuery["wind"],winds?:MapQuery["winds"])=>renderToStaticMarkup(
  <WindCards run={run} q={{fk:0,wind,winds} as unknown as MapQuery} update={()=>{}}/>);

it("offers every vector while off, and barbs only for the wind",()=>{
  expect(html()).toContain("Vectors · Off");
  expect(html()).toContain("Horizontal vorticity");
  expect(html()).not.toContain("Barbs");
  expect(html({frame:"ground",k:0,style:"arrows"})).toContain("<option value=\"barbs\">");
  expect(html({frame:"ground",k:0,style:"arrows",vector:"hvort"})).toContain("<option value=\"barbs\" disabled=\"\">");
});

it("shows a card per vector layer and stops adding at four",()=>{
  const w={frame:"ground",k:0,style:"arrows" as const};
  expect(html(w)).not.toContain("Remove");
  const two=html(w,[{...w,vector:"hvort"}]);
  expect(two).toContain("Vectors 1 · Wind");
  expect(two).toContain("Vectors 2 · Horizontal vorticity");
  expect(two).not.toContain("Up to 4");
  expect(html(w,[w,w,w])).toContain("Up to 4");
});

it("keeps further vectors' places in the request when storm motion is unknown",()=>{
  const w={frame:"ground",k:0,style:"arrows" as const};
  const q={t:0,fill:"dbz",fk:0,contour:"",ck:0,levels:"",maxpix:900,wind:w,
    winds:[{...w,frame:"storm"},{...w,k:1,vector:"hvort"}]};
  const sent=(q:MapQuery)=>JSON.parse(new URLSearchParams(mapUrl(q).split("?")[1]).get("winds")!);
  expect(sent(q)).toEqual([null,{frame:"ground",k:1,vector:"hvort"}]);
  expect(sent({...q,motion:[1,2]})[0]).toEqual({frame:"storm",k:0});
  expect(contourStyleOnly(q,{...q,winds:[q.winds[0],{...q.winds[1],color:"#ff0000"}]})).toBe(true);
  expect(contourStyleOnly(q,{...q,winds:[q.winds[0],{...q.winds[1],k:0}]})).toBe(false);
  expect(withWinds(q,windList(q).slice(1))).toMatchObject({wind:q.winds[0],winds:[q.winds[1]]});
});

it("saves further vectors, also on linked maps, and rejects bad ones",()=>{
  const source={...run,path:"/r",model:"m",times:[0],fields:[{name:"dbz",label:"Z",group:"",units:"dBZ",ndim:3}]} as unknown as RunInfo;
  const w={frame:"ground",k:0,style:"arrows" as const}, winds=[{...w,vector:"hvort",color:"#ffd166"}];
  const one={mode:"map" as const,t:0,fill:"dbz",fk:0,contour:"",ck:0,levels:"5",maxpix:900,wind:w,winds};
  const view={x0:0,x1:1,y0:0,y1:1};
  expect(restore(JSON.stringify(settings(source,one,view)),source,900).query).toMatchObject({wind:w,winds});
  const two=updatePanel(splitPanel(one,0),1,{...one,winds:[...winds,w]});
  expect(panelQuery(two,1).winds).toEqual([...winds,w]);
  expect(panelQuery(restore(JSON.stringify(settings(source,two,view)),source,900).query,1).winds).toEqual([...winds,w]);
  for(const bad of [{winds:[{...w,k:9}]},{winds:[w,w,w,w]},{wind:undefined}])
    expect(()=>restore(JSON.stringify({...settings(source,one,view),...bad}),source,900)).toThrow(/wind/);
});
