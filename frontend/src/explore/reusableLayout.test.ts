import {expect,it} from "vitest";
import {applyLayout,reusableLayout} from "./reusableLayout";
import {addTile,insertId,loadLayout,panels,restoreFocus,saveLayout,sessionFocus,workspace} from "./workspace";
import type {MapQuery} from "../shared/api";

const run={fields:["w","dbz"].map(name=>({name,label:name,units:"",ndim:3,group:""})),
  contour:"w",model:"demo",path:"/private",times:[0,60],z:[0,2],nk:2};
const q:MapQuery={mode:"linked",fill:"dbz",fk:0,contour:"w",ck:1,levels:"5",t:0,maxpix:900,
  second:{field:"w",k:1,bounds:[-10,10],folder:"/member",hold:0}};
const w=insertId(workspace(1),0,"column");
const current:MapQuery={mode:"map",t:1,fill:"w",fk:0,contour:"",ck:0,levels:"5",maxpix:900};

it("reuses layer choices by height without exporting sources or changing time",()=>{
  const text=JSON.stringify(reusableLayout(w,q,run,true));
  expect(text).not.toMatch(/private|member|hold/);
  const next=applyLayout(JSON.parse(text),current,{...run,z:[0,1,2.1],nk:3});
  expect(next.q).toMatchObject({t:1,fill:"dbz",ck:2,second:{field:"w",k:2,bounds:[-10,10]}});
  expect(saveLayout(next.w)).toEqual(saveLayout(w));
  expect(()=>applyLayout(JSON.parse(text),current,{...run,fields:run.fields.slice(0,1)})).toThrow(/dbz/);
});

it("omits science and keeps existing linked sources and settings",()=>{
  const file=reusableLayout(w,q,run,false);
  expect(file).not.toHaveProperty("layers");
  expect(applyLayout(file,q,run).q.second).toEqual(q.second);
  expect(panels(applyLayout(file,current,run).q)[0].field).toBe("w");
  expect(()=>applyLayout({...file,maps:5},current,run)).toThrow(/layout/);
});

it("restores a 3D tile and rejects invalid surfaces",()=>{
  const scene=addTile(w,"scene");
  const file=reusableLayout(scene,{...q,scene:true},run,true);
  const next=applyLayout(file,current,run);
  expect(next.q).toMatchObject({scene:true,surfaces:[{field:"w",iso:10}]});
  expect(next.w.tiles[0].kind).toBe("scene");
  expect(()=>applyLayout(JSON.parse(JSON.stringify(file).replace('"iso":10','"iso":null')),current,run)).toThrow(/surfaces/);
});

it("restores the active map and maximized section even with new tile IDs",()=>{
  const tiled=addTile({...w,next:12},"section");
  const view={position:"maximize",previous:"float",size:42};
  const focus=sessionFocus({...tiled,full:tiled.tiles[0].id},w.ids[1],view);
  const fresh=loadLayout(workspace(2),saveLayout(tiled));
  const back=restoreFocus(fresh,focus);
  expect(back.workspace.selected).toBe(fresh.ids[1]);
  expect(back.workspace.full).toBe(fresh.tiles[0].id);
  expect(back.sectionOwner).toBe(fresh.ids[1]);
  expect(back.sectionView).toEqual(view);
  expect(restoreFocus(fresh).workspace.selected).toBe(fresh.ids[0]);
  expect(()=>restoreFocus(fresh,{...focus,full:9})).toThrow(/view/);
  const zoom:[number,number,number,number]=[.1,.6,0,.5];
  expect(restoreFocus(fresh,{...focus,sectionView:{...view,zoom}}).sectionView.zoom).toEqual(zoom);
  expect(()=>restoreFocus(fresh,{...focus,sectionView:{...view,zoom:[.6,.1,0,2]}})).toThrow(/position/);
  expect(()=>restoreFocus(fresh,{...focus,sectionView:{...view,size:0}})).toThrow(/position/);
});
