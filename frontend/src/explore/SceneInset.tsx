// The 3D view's inset map: the selected map's picture around the storm, with the 3D area's box.
import { useLayoutEffect, useRef } from "react";
import type { RunInfo } from "../shared/api";
import type { View } from "../shared/map";

type Box = RunInfo["extent"];

/** The x, y box (km) holding the drawn surfaces, less the outer 2% of points on each side (stray cells). */
export function footprint(surfaces:(Float32Array|undefined)[]):Box|undefined {
  const points=surfaces.reduce((n,s)=>n+(s?.length??0)/3,0), step=3*Math.ceil(points/5000);
  const x:number[]=[], y:number[]=[];
  for(const s of surfaces) if(s) for(let i=0;i<s.length;i+=step) {x.push(s[i]);y.push(s[i+1]);}
  if(!x.length) return;
  const ends=(v:number[])=>{v.sort((a,b)=>a-b); const cut=Math.floor(v.length*.02); return [v[cut],v[v.length-1-cut]];};
  const [a,b]=ends(x), [c,d]=ends(y);
  return [a,b,c,d];
}

/** What the inset shows: a box with a quarter of its size around it, inside the domain. Edges
 * sit on twentieths of the domain, so the inset holds still while the storm changes a little. */
export function around([x0,x1,y0,y1]:Box,[a,b,c,d]:Box):Box {
  const side=(lo:number,hi:number,p:number,q:number)=>{
    const step=(hi-lo)/20, pad=(q-p)/4;
    return [Math.max(lo,lo+Math.floor((p-pad-lo)/step)*step),Math.min(hi,lo+Math.ceil((q+pad-lo)/step)*step)];
  };
  const [w,e]=side(x0,x1,a,b), [s,n]=side(y0,y1,c,d);
  return [w,e,s,n];
}

/** Where km (x, y) falls in a w × h inset that fits the given area; scale: px per km. */
export function insetFrame([x0,x1,y0,y1]:Box, w:number, h:number) {
  const scale=Math.min(w/(x1-x0),h/(y1-y0));
  return {scale, X:(x:number)=>w/2+(x-(x0+x1)/2)*scale, Y:(y:number)=>h/2-(y-(y0+y1)/2)*scale};
}

const W=140, H=110;

export function SceneInset({extent,box,mapCanvas,view,revision}:{
  extent:Box; box:Box; mapCanvas:HTMLCanvasElement|null; view?:View; revision:number; // (revision: the map was redrawn)
}) {
  const ref=useRef<HTMLCanvasElement>(null);
  const {scale,X,Y}=insetFrame(extent,W-8,H-8);
  useLayoutEffect(()=>{
    const ctx=ref.current!.getContext("2d")!;
    ctx.setTransform(2,0,0,2,0,0);
    ctx.clearRect(0,0,W,H);
    ctx.translate(4,4);
    const [x0,x1,y0,y1]=extent;
    ctx.save();
    ctx.beginPath(); ctx.rect(X(x0),Y(y1),(x1-x0)*scale,(y1-y0)*scale); ctx.clip();
    if(view && mapCanvas?.width && mapCanvas.height) ctx.drawImage(mapCanvas,X(view.x0),Y(view.y1),
      (view.x1-view.x0)*scale,(view.y1-view.y0)*scale);
    ctx.restore();
    ctx.strokeStyle="#91b4d1"; ctx.strokeRect(X(x0),Y(y1),(x1-x0)*scale,(y1-y0)*scale);
    const [a,b,c,d]=box;
    ctx.strokeStyle="#101c2b"; ctx.lineWidth=4; ctx.strokeRect(X(a),Y(d),(b-a)*scale,(d-c)*scale);
    ctx.strokeStyle="#fbbf24"; ctx.lineWidth=2; ctx.strokeRect(X(a),Y(d),(b-a)*scale,(d-c)*scale);
  },[extent,box,mapCanvas,view,revision]);
  return <canvas ref={ref} className="scene-inset" width={2*W} height={2*H} role="img" aria-label="Inset map with the 3D area outlined"/>;
}
