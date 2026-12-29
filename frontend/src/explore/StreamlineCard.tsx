import { useEffect, useMemo, useState } from "react";
import type { MapQuery, RunInfo } from "../shared/api";
import { sameSeed, type Highlight, type Seed, type scene } from "./scene";

import {parcelColors} from "../shared/parcelData";

export type StreamSelection = {pick?:Seed;pins:Highlight[];field:string};
type Profile = {distance:number[]; values:(number|null)[]};
const [selected,...colors]=parcelColors;

function Plot({profiles, lines, label}: {profiles:(Profile|null)[]; lines:Highlight[]; label:string}) {
  let lo=Infinity, hi=-Infinity, left=0, right=0;
  for (const p of profiles) {
    if (!p) continue;
    left = Math.min(left,p.distance[0]);
    right = Math.max(right,p.distance[p.distance.length-1]);
    for (const v of p.values) if (v !== null) { lo=Math.min(lo,v); hi=Math.max(hi,v); }
  }
  if (!isFinite(lo)) return <p>No values at this output.</p>;
  if (lo===hi) { lo-=.5; hi+=.5; }
  const x = (s:number) => 72 + 310*(s-left)/(right-left || 1);
  const y = (v:number) => 12 + 116*(hi-v)/(hi-lo);
  return <svg viewBox="0 0 404 173" role="img" aria-label={label+" by distance from seed in km"}
    style={{width:"100%",display:"block",fontSize:12,fill:"currentColor"}}>
    {[lo,(lo+hi)/2,hi].map(v=><g key={v}>
      <text x="66" y={y(v)+4} textAnchor="end">{+v.toPrecision(4)}</text>
      <path d={`M72 ${y(v)}H382`} stroke="var(--line)"/>
    </g>)}
    <path d={`M${x(0)} 12V128`} stroke="var(--dim)" strokeDasharray="4 3"/>
    {profiles.map((p,i)=>{
      if (!p) return null;
      let path = "", move = true;
      p.values.forEach((v,j)=>{
        if (v===null) { move=true; return; }
        path += (move?"M":"L")+x(p.distance[j])+" "+y(v);
        move=false;
      });
      return <path key={i} d={path} stroke={lines[i].color} strokeWidth={2} fill="none"/>;
    })}
    <text x="72" y="145">{left.toFixed(1)}</text>
    <text x="382" y="145" textAnchor="end">{right.toFixed(1)}</text>
    <text x="227" y="165" textAnchor="middle">Distance from seed (km)</text>
  </svg>;
}

export function StreamlineCard({selection,change,run,shown,view}: {
  selection:StreamSelection; change:(next:StreamSelection)=>void;
  run:RunInfo; shown:MapQuery; view:ReturnType<typeof scene>;
}) {
  const {pick,pins,field}=selection;
  const lines = useMemo(()=>pick && !pins.some(p=>sameSeed(p.seed,pick))
    ? [{seed:pick,color:selected},...pins] : pins,[pins,pick]);
  const {stream,sceneBox,motion,t,ztop} = shown;
  const body = lines.length && stream && (stream.frame!=="storm" || motion)
    ? JSON.stringify({source:run.source,t,stream:{...stream,top:ztop},scene_box:sceneBox,motion,field,seeds:lines.map(l=>l.seed)})
    : "";
  const [result,setResult] = useState<{body:string; profiles?:(Profile|null)[]; error?:string}>();
  useEffect(()=>{
    view.highlight(lines);
  },[lines,view]);
  useEffect(()=>()=>view.highlight([]),[view]);
  useEffect(()=>{
    if (!body) return;
    const controller = new AbortController();
    async function sample() {
      try {
        const response = await fetch("api/streamline",{method:"POST",headers:{"Content-Type":"application/json"},
          body,signal:controller.signal});
        const data = await response.json();
        if (!response.ok) throw new Error(typeof data.detail==="string"?data.detail:"Streamline unavailable");
        if (!controller.signal.aborted) setResult({body,profiles:data});
      } catch (e) {
        if (!controller.signal.aborted) setResult({body,error:String(e)});
      }
    }
    void sample();
    return ()=>controller.abort();
  },[body]);
  if (!lines.length) return null;
  const data = result?.body===body ? result : undefined;
  const options = [{name:"_speed",label:"Speed in streamline frame (m/s)"},
    ...(view.hasVorticity() || field==="_ws" ? [{name:"_ws",label:"Streamwise vorticity (1/s)"}] : []),
    ...run.fields.filter(f=>f.ndim===3).map(f=>({name:f.name,label:f.label+(f.units?" ("+f.units+")":"")}))];
  const free = colors.find(color=>!pins.some(p=>p.color===color));
  return <section className="bar" aria-label="Streamline samples">
    <strong>Streamlines · {stream?.frame} frame</strong>
    <button style={{marginLeft:"auto"}} onClick={()=>change({field,pins:[]})}>Close</button>
    <select aria-label="Sample along streamlines" style={{maxWidth:"100%"}} value={field}
      onChange={e=>change({...selection,field:e.target.value})}>
      {options.map(o=><option key={o.name} value={o.name}>{o.label}</option>)}
    </select>
    {data?.profiles ? <Plot profiles={data.profiles} lines={lines} label={options.find(o=>o.name===field)?.label??field}/>
      : <div role="status">{data?.error || (body?"Sampling…":"No traced lines at this output.")}</div>}
    {lines.map(({seed,color},i)=><div key={color} style={{color,width:"100%",display:"flex",alignItems:"center",gap:6}}>
      <span>{color===selected?"Selected":"Pin "+(colors.indexOf(color)+1)} · {seed.map(v=>+v.toFixed(2)).join(", ")} km</span>
      {data?.profiles?.[i]===null && <small>Unavailable</small>}
      {color===selected ? <button disabled={!free} onClick={()=>{
        if (free) change({field,pins:[...pins,{seed,color:free}]});
      }}>Pin</button> : <button aria-label={"Unpin "+(colors.indexOf(color)+1)} onClick={()=>{
        change({field,pins:pins.filter(p=>p.color!==color),pick:pick && sameSeed(pick,seed)?undefined:pick});
      }}>Unpin</button>}
    </div>)}
  </section>;
}
