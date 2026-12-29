// What a map pane draws over its canvas, in percent of the pane: boxes, the measure line,
// the section and its ends, storm fixes, sounding points and the cursor (moved out of App).
import { useEffect, useState, type ReactNode } from "react";
import type { View } from "../shared/map";
import { moveEnd, type Line } from "./Tracking";

/** Draws its children again whenever the maps move, without a render of the whole app. */
export function Follow({moves,children}:{moves:Set<()=>void>;children:()=>ReactNode}) {
  const [,again]=useState(0);
  useEffect(()=>{
    const move=()=>again(n=>n+1);
    moves.add(move);
    return ()=>{moves.delete(move);};
  },[moves]);
  return children();
}

type Box = [number, number, number, number] | undefined;
type Fix = { x: number; y: number; source?: string };

/** The section's line and its ends. With `move`, dragging A or B redraws the line; releasing passes it on. */
export function Transect({view,section,extent,move,names="AB"}:{names?:string;view:View;section:Line;extent?:Line;move?:(line:Line)=>void}) {
  // dx, dy: where the marker was gripped, from its centre (px)
  const [pull,setPull]=useState<{i:number;dx:number;dy:number;to?:[number,number]}>();
  const X=(x:number)=>100*(x-view.x0)/(view.x1-view.x0), Y=(y:number)=>100*(view.y1-y)/(view.y1-view.y0);
  const line=pull?.to && extent ? moveEnd(section,pull.i,pull.to,extent) : section;
  return <>
    <svg className="transect" viewBox="0 0 100 100" preserveAspectRatio="none">
      <line x1={X(line[0])} y1={Y(line[1])} x2={X(line[2])} y2={Y(line[3])}
        vectorEffect="non-scaling-stroke" stroke="black" strokeWidth="2" />
    </svg>
    {[0,2].map(i => <span key={i} className={"endpoint"+(move?" movable":"")} title={move && "Drag to move the section's end"}
      style={{left:X(line[i])+"%",top:Y(line[i+1])+"%"}}
      onPointerDown={move && (e=>{
        if(e.button!==0 || !e.isPrimary) return;
        e.stopPropagation(); // (the map would pan)
        e.currentTarget.setPointerCapture(e.pointerId);
        const r=e.currentTarget.getBoundingClientRect();
        setPull({i,dx:e.clientX-r.left-r.width/2,dy:e.clientY-r.top-r.height/2});
      })}
      onPointerMove={e=>{
        if(!pull) return;
        e.stopPropagation();
        const r=e.currentTarget.parentElement!.getBoundingClientRect();
        setPull({...pull,to:[view.x0+(e.clientX-pull.dx-r.left)/r.width*(view.x1-view.x0),
          view.y1-(e.clientY-pull.dy-r.top)/r.height*(view.y1-view.y0)]});
      }}
      onPointerUp={()=>{if(pull?.to) move?.(line);setPull(undefined);}}
      onPointerCancel={()=>setPull(undefined)} onLostPointerCapture={()=>setPull(undefined)}>{names[i/2]}</span>)}
  </>;
}

export function MapMarks({view,boxes,measure,hover,section,extent,moveSection,track,drawnTime,ghost,samples,crosshair}:{
  view:View; boxes:{box:Box;color:string;round?:boolean;outline?:boolean}[]; measure:number[]|null; hover:{x:number;y:number;sectionMap?:number}|null;
  section?:Line; extent?:Line; moveSection?:(line:Line)=>void; track?:Record<string,Fix>; drawnTime:number; ghost?:[number,number];
  samples:({x:number;y:number}|undefined)[]; crosshair:boolean;
}) {
  const X=(x:number)=>100*(x-view.x0)/(view.x1-view.x0), Y=(y:number)=>100*(view.y1-y)/(view.y1-view.y0);
  const at=(x:number,y:number)=>({left:X(x)+"%",top:Y(y)+"%"});
  const [a,b,c=hover?.x,d=hover?.y]=measure??[];
  return <>
    {boxes.map(({box,color,round,outline})=>box && <svg key={color} className="transect" viewBox="0 0 100 100" preserveAspectRatio="none">
      <rect rx={round?50*(box[1]-box[0])/(view.x1-view.x0):undefined} ry={round?50*(box[3]-box[2])/(view.y1-view.y0):undefined} x={X(box[0])} y={Y(box[3])} width={100*(box[1]-box[0])/(view.x1-view.x0)}
        height={100*(box[3]-box[2])/(view.y1-view.y0)}
        fill={outline?"none":color+"22"} stroke={color} strokeDasharray="5 3" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
    </svg>)}
    {measure && measure.length>=2 && c!==undefined && d!==undefined && <svg className="transect" viewBox="0 0 100 100" preserveAspectRatio="none">
      <line x1={X(a)} y1={Y(b)} x2={X(c)} y2={Y(d)} vectorEffect="non-scaling-stroke"
        stroke="#fbbf24" strokeWidth="2" strokeDasharray="6 4"/></svg>}
    {section && <Transect view={view} section={section} extent={extent} move={moveSection}/>}
    {track && Object.entries(track).map(([time,p])=><span key={time} className="endpoint" style={{...at(p.x,p.y),
      opacity:+time===drawnTime?1:0.55,transform:+time===drawnTime?"translate(-50%,-50%)":"translate(-50%,-50%) scale(.5)"
    }}>{p.source==="manual"?"M":p.source==="loaded"?"L":"A"}</span>)}
    {ghost && <span className="endpoint" style={{opacity:.7,...at(ghost[0],ghost[1])}}>M</span>}
    {samples.map((p,i)=>p && <span key={i} className="probe" style={at(p.x,p.y)}><small>{i+1}</small></span>)}
    {hover && crosshair && <span className={hover.sectionMap!==undefined?"section-dot":"crosshair"} style={at(hover.x,hover.y)} />}
  </>;
}
