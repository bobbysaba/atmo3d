import {useEffect,useState} from "react";
import type {useParcels} from "./Parcels";
import {held,parcelColors,sampleValues,series} from "../shared/parcelData";

type Row={id:number;slot:number;values:number[]};

function Chart({rows,times,ti,label,jump}:{rows:Row[];times:number[];ti:number;label:string;jump:(i:number)=>void}) {
  let lo=Infinity,hi=-Infinity;
  for(const row of rows) for(const v of row.values) if(Number.isFinite(v)) {
    lo=Math.min(lo,v);hi=Math.max(hi,v);
  }
  if(!Number.isFinite(lo)) return <span>{label} unavailable</span>;
  const start=times[0], span=times[times.length-1]-start||1;
  const x=(i:number)=>68+300*(times[i]-start)/span;
  const y=(v:number)=>lo===hi?52:92-80*(v-lo)/(hi-lo);
  return <div style={{width:"100%"}}>
    <strong>{label}</strong>
    {rows.map(({id,slot,values})=><span key={id} style={{color:parcelColors[slot]}}>
      {" · "}{Number.isFinite(values[ti])?+values[ti].toPrecision(4):"—"}
    </span>)}
    <svg viewBox="0 0 380 114" role="img" aria-label={label+" over time in seconds"} style={{cursor:"crosshair"}}
      onClick={e=>{
        const r=e.currentTarget.getBoundingClientRect();
        const t=start+((e.clientX-r.left)*380/r.width-68)*span/300;
        const i=Math.max(0,held(times,t));
        jump(i+1<times.length && times[i+1]-t<t-times[i]?i+1:i);
      }}>
      {[...new Set([lo,hi])].map(v=><g key={v}>
        <text x="63" y={y(v)+4} textAnchor="end">{+v.toPrecision(4)}</text>
        <path d={`M68 ${y(v)}H368`} stroke="var(--line)"/>
      </g>)}
      {rows.map(({id,slot,values})=><path key={id} stroke={parcelColors[slot]} fill="none" strokeWidth="1.7"
        d={values.map((v,i)=>Number.isFinite(v)?
          (Number.isFinite(values[i-1])?"L":"M")+x(i)+" "+y(v):"").join(" ")}/>)}
      {ti>=0 && <path d={`M${x(ti)} 6V96`} stroke="currentColor"/>}
      <text x="68" y="110">{start} s</text>
      <text x="368" y="110" textAnchor="end">{times[times.length-1]} s</text>
    </svg>
  </div>;
}

export function ParcelCard({p,ids,change,stop,choice,choose}:{p:ReturnType<typeof useParcels>;ids:(number|undefined)[];
  choice:string;choose:(field:string)=>void;change:(ids:(number|undefined)[])=>void;stop:()=>void}) {
  const rows=ids.flatMap((id,slot)=>{
    if(id===undefined) return [];
    for(const data of p.histories) {
      const col=data.ids.indexOf(id);
      if(col>=0) return [{id,slot,data,col}];
    }
    return [];
  });
  const data=rows[0]?.data;
  const units=data?.available??data?.units??{};
  const field=Object.hasOwn(units,choice)?choice:"z";
  const source=p.run.source, times=data?.times;
  const key=data && !Object.hasOwn(data.units,field)?JSON.stringify(rows.map(r=>r.id)):"";
  const [extra,setExtra]=useState<{key:string;field:string;times:number[];values?:Float32Array;error?:string}>();
  useEffect(()=>{
    if(!key || !times) return;
    const ctrl=new AbortController();
    sampleValues(source,JSON.parse(key),times,{variable:field},ctrl.signal).then(values=>{
      if(!ctrl.signal.aborted) setExtra({key,field,times,values});
    }).catch(e=>{if(!ctrl.signal.aborted) setExtra({key,field,times,error:String(e)});});
    return ()=>ctrl.abort();
  },[key,field,times,source]);
  if(!times) return <section className="bar" aria-label="Parcel histories">
    Selected parcels are unavailable in the visible sets.
    <button onClick={()=>change([])}>Close</button>
  </section>;
  const ready=extra?.key===key && extra.field===field && extra.times===times?extra:undefined;
  const ti=held(times,p.at??-Infinity), first=times.findIndex(t=>t>=p.run.times[0]);
  function jump(i:number) {
    if(first<0) return;
    stop();
    p.jumpTime(times![Math.max(first,i)]);
  }
  return <section className="bar" aria-label="Parcel histories">
    <strong>Parcels · {ti>=0?times[ti]+" s":"Before first sample"}</strong>
    <button style={{marginLeft:"auto"}} onClick={()=>change([])}>Close</button>
    <select aria-label="Parcel variable" value={field} onChange={e=>choose(e.target.value)}>
      {Object.keys(units).map(name=><option key={name} value={name}>{name} · {units[name]}</option>)}
    </select>
    {ids.map((id,slot)=>id!==undefined && <span key={id} style={{color:parcelColors[slot]}}>
      {p.sets?.sets.filter(s=>s.ids.includes(id)).map(s=>s.name).join(", ")} · ID {id} {!rows.some(r=>r.id===id) && "unavailable "}
      {slot===0?<button disabled={ids.length>=parcelColors.length} onClick={()=>change([undefined,...ids.slice(1),id])}>Pin</button>:
        <button onClick={()=>change(ids.length===2 && ids[0]===undefined?[]:ids.filter(v=>v!==id))}>Unpin</button>}
    </span>)}
    {[...new Set([field,"z"])].map(name=>name===field && key && !ready?.values?
      <span key={name} role="status">{ready?.error??"Loading parcel variable…"}</span>:
      <Chart key={name} label={(name==="z"?"Height":name)+" ("+units[name]+")"} times={times} ti={ti} jump={jump}
        rows={rows.map(({id,slot,data,col},j)=>({id,slot,values:name===field && key?
          times.map((_,i)=>ready!.values![i*rows.length+j]):series(data,name,col)}))}/>)}
    {first>=0 && <input aria-label="Parcel inspection time" type="range" style={{width:"100%"}} min={first}
      max={times.length-1} value={Math.max(first,ti)} onChange={e=>jump(e.target.valueAsNumber)}/>}
  </section>;
}
