import "./soundings.css";
import {Activity} from "./Activity";
import type {Track} from "./Tracking";
import {useEffect, useState, useMemo, useRef} from "react";
import {parcelImage, motionPosition} from "./soundingZoom";
import {wheelFactor} from "../shared/map";
import {zoomKey} from "./plotZoom";
import {movePlot,plotAt,zoomBox,type Axis,type Axes,type Limits} from "./soundingZoom";
import type {RunInfo} from "../shared/api";

export type Sample = {mode?:"live"|"storm"; group?:"B"; x:number; y:number; t:number; box?:[number,number,number,number]};
export function sampleAt(p:Sample,t:number,track:Track,extent:RunInfo["extent"]):Sample & {gap?:string} {
  if(!p.mode) return p;
  if(p.mode==="live") return {...p,t};
  const origin=track[p.t], fix=track[t];
  if(!origin || !fix) return {...p,t,gap:"Missing active track fix at the anchor or displayed output"};
  const dx=fix.x-origin.x, dy=fix.y-origin.y;
  const x=p.x+dx, y=p.y+dy;
  const [a,b,c,d]=p.box??[p.x,p.x,p.y,p.y];
  const box:RunInfo["extent"]=[a+dx,b+dx,c+dy,d+dy];
  const [w,e,s,n]=extent;
  if(box[0]<w || box[1]>e || box[2]<s || box[3]>n) return {...p,t,gap:"Outside the grid"};
  return {...p,x,y,t,box:p.box && box};
}

type Result = {timing?:{profiles:number;chart:number;request:number};motions:(number[]|null)[];surface:number[]|null;axes:Axes; image:string; rows:string[][]; pressure:Record<string,string[]>; sizes:string[]};

const sampleColors=["#38bdf8","#f472b6","#a3e635","#fbbf24"];

export function parameterRows(data:Pick<Result,"rows"|"pressure">,pressure:boolean,common:boolean) {
  return data.rows.flatMap(([name,...cells])=>{
    if(common && !/\b(LCL|LFC|shear|SRH)\b/.test(name)) return [];
    return [[name,...(pressure ? data.pressure[name] ?? cells : cells)]];
  });
}

function Chart({data,parcel,limits,change,last}:{last:React.RefObject<Axis|undefined>;data:Result;parcel:string;limits:Limits;change:(next:Limits)=>void}) {
  const [enlarge,setEnlarge]=useState(false);
  const chart=useRef<HTMLDivElement>(null);
  const [hover,setHover]=useState<Axis>();
  const [drag,setDrag]=useState<{id:number;key:Axis;pan:boolean;start:number[];end:number[]}>();
  const [wheel,setWheel]=useState<{key:Axis;anchor:number[];factor:number}>();
  const [pending,setPending]=useState<{axes:Axes;view:NonNullable<typeof drag|typeof wheel>}>();
  useEffect(()=>{setPending(undefined);setDrag(undefined);setWheel(undefined);},[data.axes]);
  const image=useMemo(()=>parcelImage(data.image,parcel),[data.image,parcel]);
  const {transform}=data.axes.hodo;
  const surface=motionPosition(transform,data.surface);
  function coords(e:{clientX:number;clientY:number}) {
    const r=chart.current!.getBoundingClientRect();
    return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height];
  }
  useEffect(()=>{
    const node=chart.current!;
    function scroll(e:WheelEvent) {
      const anchor=coords(e), key=plotAt(data.axes,anchor);
      if(!key || !e.deltaY) return;
      e.preventDefault();
      if(drag) return;
      const scale=wheelFactor(e.deltaY,e.deltaMode,e.ctrlKey);
      setWheel(old=>{
        const last=old?.key===key?old:undefined;
        const factor=Math.max(.05,Math.min(5,(last?.factor??1)*scale));
        if(!limits[key] && factor>=1) return;
        return {key,anchor:last?.anchor??anchor,factor};
      });
    }
    node.addEventListener("wheel",scroll,{passive:false});
    return ()=>node.removeEventListener("wheel",scroll);
  },[data.axes,limits,drag?.id]);
  useEffect(()=>{
    if(!wheel) return;
    const {key,anchor,factor}=wheel;
    const timer=setTimeout(()=>{
      const next=movePlot(data.axes,key,anchor,anchor,factor);
      setWheel(undefined);
      if(next && factor!==1) {
        setPending({axes:data.axes,view:wheel});
        change({...limits,...next});
      }
    },140);
    return ()=>clearTimeout(timer);
  },[wheel,data.axes,limits,change]);
  const box=drag && !drag.pan?[...drag.start,...drag.end]:undefined;
  const preview=drag?.pan?drag:wheel??(pending?.axes===data.axes?pending.view:undefined);
  const clip=([l,t,r,b]:number[])=>"inset("+[t,1-r,1-b,l].map(n=>100*n+"%").join(" ")+")";
  const plots=<>
      <img draggable={false} alt="Skew-T and hodograph" src={image} style={{width:"100%",display:"block"}}/>
      <svg viewBox="0 0 648 362.88" style={{position:"absolute",inset:0,pointerEvents:"none",
        clipPath:clip(data.axes.hodo.frame)}} fill="none" stroke="#22d3ee">
        {data.motions.map((motion,i)=>{
          const pos=motionPosition(transform,motion);
          return pos && <g key={i}>
            <circle cx={pos[0]} cy={pos[1]} r={4.5} strokeWidth={1.6}/>
            {!i && surface && <line x1={pos[0]} y1={pos[1]} x2={surface[0]} y2={surface[1]} strokeDasharray="1 1.5" strokeWidth={.9}/>}
          </g>;
        })}
      </svg>
  </>;
  return <>
    <div className="bar">
      <button disabled={!limits.skew} onClick={()=>change({hodo:limits.hodo})}>Reset Skew-T</button>
      <button disabled={!limits.hodo} onClick={()=>change({skew:limits.skew})}>Reset hodograph</button>
      <button className="snd-enlarge" aria-pressed={enlarge} onClick={()=>setEnlarge(!enlarge)}>
        {enlarge?"Fit plots":"Enlarge plots"}
      </button>
      <span className="snd-hint">Scroll to zoom, drag to pan, Shift-drag a box to zoom to it. Double-click or 0 resets.</span>
    </div>
    <div className="snd-scroll" tabIndex={0} role="region" aria-label="Sounding plots">
    <div ref={chart} data-enlarge={enlarge} className="snd-chart"
      style={{cursor:drag?(drag.pan?"grabbing":"crosshair"):hover?"grab":"crosshair"}}
      onPointerLeave={()=>setHover(undefined)}
      onDoubleClick={e=>{
        const key=plotAt(data.axes,coords(e));
        setWheel(undefined);
        if(key && limits[key]) change({...limits,[key]:undefined});
      }}
      onPointerDown={e=>{
        if(e.button || !e.isPrimary) return;
        const start=coords(e), key=plotAt(data.axes,start);
        if(!key) return;
        setWheel(undefined);
        e.currentTarget.setPointerCapture(e.pointerId);
        setDrag({id:e.pointerId,key,pan:!e.shiftKey,start,end:start});
      }}
      onPointerMove={e=>{
        const end=coords(e);
        if(drag) {
          if(drag.id===e.pointerId) setDrag({...drag,end});
        } else {
          const key=plotAt(data.axes,end);
          setHover(e.shiftKey?undefined:key);
          last.current=key??last.current;
        }
      }}
      onLostPointerCapture={e=>{if(drag?.id===e.pointerId) setDrag(undefined);}}
      onPointerUp={e=>{
        if(!drag || drag.id!==e.pointerId) return;
        setDrag(undefined);
        const {key,start,pan}=drag, end=coords(e);
        if(pan && Math.hypot(end[0]-start[0],end[1]-start[1])<.004) return;
        const next=pan?movePlot(data.axes,key,start,end):zoomBox(data.axes,start,end);
        if(next) {
          if(pan) setPending({axes:data.axes,view:{...drag,end}});
          change({...limits,...next});
        }
      }}>
      {plots}
      {preview && <div aria-hidden style={{position:"absolute",inset:0,overflow:"hidden",pointerEvents:"none",
        clipPath:clip(data.axes[preview.key].frame),background:"var(--panel)"}}>
        <div style={{position:"absolute",inset:0,clipPath:clip(data.axes[preview.key].frame),
          transformOrigin:"anchor" in preview?preview.anchor.map(n=>100*n+"%").join(" "):undefined,
          transform:"factor" in preview?"scale("+1/preview.factor+")":
            "translate("+preview.end.map((n,i)=>100*(n-preview.start[i])+"%").join(",")+")"}}>{plots}</div>
      </div>}
      {box && <span style={{position:"absolute",border:"1px solid cyan",left:100*Math.min(box[0],box[2])+"%",
        top:100*Math.min(box[1],box[3])+"%",width:100*Math.abs(box[2]-box[0])+"%",height:100*Math.abs(box[3]-box[1])+"%"}}/>}
    </div>
    </div>
  </>;
}

export type SoundingOptions={display:string;parcel:string;storm:string;units:string;common:boolean;pressure:boolean;base?:boolean;limits:Limits};
export function Soundings({initial,changed,run,points,remove,close,pick,picking,track,mode,pin,domain,focus}:{
    initial?:SoundingOptions;changed?:(options:SoundingOptions)=>void;track:Track;run:RunInfo;picking:boolean;points:ReturnType<typeof sampleAt>[];
    mode:(i:number,value:Sample["mode"])=>void;pin:(i:number)=>void;domain:()=>void;focus:()=>void;
    remove:(i:number)=>void;close:()=>void;pick:()=>void}) {
  const [display,setDisplay]=useState(initial?.display??"Both");
  const [parcel,setParcel]=useState(initial?.parcel??"ml");
  const [storm,setStorm]=useState(initial?.storm??"rm");
  const [units,setUnits]=useState(initial?.units??"m/s");
  const [common,setCommon]=useState(initial?.common??false);
  const [pressure,setPressure]=useState(initial?.pressure??false);
  const [wantBase,setBase]=useState(initial?.base??false);
  const base=wantBase && !!run.base_state; // (the run's base state behind the soundings)
  const [limits,setLimits]=useState<Limits>(initial?.limits??{});
  useEffect(()=>changed?.({display,parcel,storm,units,common,pressure,base,limits}),
    [changed,display,parcel,storm,units,common,pressure,base,limits]);
  const [data,setData]=useState<Result>();
  const [attempt,retry]=useState(0);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const request=useRef<AbortController|null>(null);
  const chart=useRef<{profiles:string;key:string;image:string;axes:Axes}|null>(null);
  const active=storm==="track"?track:undefined;
  useEffect(()=>{
    setError(""); setBusy(!!points.length);
    if(!points.length) {setData(undefined);return;}
    const missing=points.find(p=>p.gap);
    if(missing) {
      setData(undefined);setBusy(false);
      setError(missing.gap+" at "+run.time_labels[missing.t]+". Change time or sampling mode.");
      return;
    }
    const samples=points.map(({x,y,t,box})=>({x,y,t,box,motion:active?.[t]?.motion}));
    if(active) {
      const gap=points.find(p=>!active[p.t]?.motion);
      if(gap) {
        setData(undefined);
        setBusy(false);
        setError("No tracked motion at "+run.time_labels[gap.t]+". Add adjacent fixes or choose another motion.");
        return;
      }
    }
    const ctrl=new AbortController();
    request.current=ctrl;
    const profiles=JSON.stringify([run.source,points,units,base]);
    const key=profiles+JSON.stringify(limits);
    const drawn=chart.current?.key===key?chart.current:null;
    if(chart.current?.profiles!==profiles) setData(undefined);
    const start=performance.now();
    fetch("api/soundings",{method:"POST",headers:{"Content-Type":"application/json"},
      signal:ctrl.signal,body:JSON.stringify({points:samples,render:drawn?"motion":"layers",base,storm,units,source:run.source,...limits})}).then(async r=>{
      const body=await r.json();
      if(!r.ok) throw Error(typeof body.detail==="string"?body.detail:"Invalid sounding request");
      if(ctrl.signal.aborted) return;
      if(body.timing) body.timing.request=Math.round(performance.now()-start);
      chart.current=drawn??{profiles,key,image:body.image,axes:body.axes};
      setData({...body,...chart.current});
    }).catch(e=>{if(!ctrl.signal.aborted) {setData(undefined);setError(String(e));}})
      .finally(()=>{if(!ctrl.signal.aborted) setBusy(false);});
    return ()=>ctrl.abort();
  },[points,run.source,limits,storm,units,base,active,attempt]);
  // Zoom keys act on the plot last pointed at, else on both. The panel keeps the focus, as the
  // plots cannot hold it while they redraw.
  const panel=useRef<HTMLElement>(null), lastPlot=useRef<Axis>(undefined);
  const zoomKeys=(e:React.KeyboardEvent)=>{
    const factor=(e.target as Element).closest("input,select")?undefined:zoomKey(e);
    if(factor===undefined) return;
    e.preventDefault();
    if(!data || busy) return;
    panel.current!.focus({preventScroll:true});
    const keys:Axis[]=lastPlot.current?[lastPlot.current]:["skew","hodo"];
    setLimits(keys.reduce<Limits>((next,key)=>{
      const [l,t,r,b]=data.axes[key].frame, centre=[(l+r)/2,(t+b)/2];
      return factor?{...next,...movePlot(data.axes,key,centre,centre,factor)}:{...next,[key]:undefined};
    },limits));
  };
  return <aside ref={panel} tabIndex={-1} onKeyDown={zoomKeys} onPointerDownCapture={focus} className="soundings" aria-label="Soundings"
    onMouseDown={e=>{if((e.target as Element).closest(".snd-chart")) {e.preventDefault();panel.current!.focus({preventScroll:true});}}}>
    {busy&&<Activity label={data?"Updating motion":"Drawing soundings"} cancel={()=>{
      request.current?.abort();setBusy(false);setData(undefined);setError("Request canceled.");
    }}/>}
    <div className="bar sounding-head">
      <strong>Soundings · {points.length}/4</strong>
      {picking ? "Click a point or drag an area on the map. Esc cancels." :
        points.length<4 ? <button onClick={pick}>Add sounding</button> : "Four soundings"}
      {points.length<4 && <button onClick={domain}>Live domain mean</button>}
      <label>Show<select value={display} onChange={e=>setDisplay(e.target.value)}>
        <option>Both</option><option>Plots</option><option>Parameters</option>
      </select></label>
      <button onClick={close}>Close</button>
    </div>
    <div className="bar snd-options">
      <label>Parcel <select value={parcel} onChange={e=>{setParcel(e.target.value);}}>
        <option value="sb">SB · Surface-based</option><option value="ml">ML · Mixed layer</option>
        <option value="mu">MU · Most unstable</option>
      </select></label>
      <label>Storm motion <select value={storm} onChange={e=>{setStorm(e.target.value);}}>
        {run.track_metrics && <option value="track">Active track</option>}
        <option value="rm">Bunkers right</option><option value="lm">Bunkers left</option>
        <option value="mean">0–6 km mean</option><option value="domain">Domain motion</option>
      </select></label>
      <label>Wind <select value={units} onChange={e=>{
        setData(undefined); setUnits(e.target.value); setLimits({skew:limits.skew});
      }}><option>m/s</option><option>kt</option></select></label>
      <label>Levels <select value={pressure?"hPa":"m"} onChange={e=>setPressure(e.target.value==="hPa")}>
        <option value="m">m AGL</option><option>hPa</option>
      </select></label>
      {run.base_state && <label title="The domain mean of the run's base state at the first output"><input type="checkbox" checked={base}
        onChange={e=>{setData(undefined);setBase(e.target.checked);}}/>Base state</label>}
    </div>
    <div className="snd-samples">
      {points.map((p,i)=><div className="sample-row" key={i}>
        <strong style={{color:sampleColors[i]}}>#{i+1}</strong>
        <span>{p.group && "Group B · "}{run.time_labels[p.t]} · {p.box?"Box mean":"Point"} {data?.sizes[i]}
          {p.gap?<small>{p.gap}</small>:<small>({p.x.toFixed(2)}, {p.y.toFixed(2)}) km</small>}
        </span>
        <select aria-label={"Sampling mode for sounding "+(i+1)} value={p.mode??""}
          onChange={e=>mode(i,(e.target.value || undefined) as Sample["mode"])}>
          <option value="">Fixed</option><option value="live">Live</option>
          {run.track_metrics && <option value="storm">Storm-relative · active track</option>}
        </select>
        {p.mode && <button disabled={!!p.gap || points.length>=4} onClick={()=>pin(i)}>Pin copy</button>}
        <button aria-label={"Remove sounding "+(i+1)} onClick={()=>{setData(undefined);setLimits({});remove(i);}}>Remove</button>
      </div>)}
    </div>
    {data?.timing && !busy && <details className="timings"><summary>Request timings</summary><small>Profiles {data.timing.profiles} ms · Plot {data.timing.chart} ms · Request {data.timing.request} ms</small></details>}
    {error && <div role="alert">{error} <button onClick={()=>retry(n=>n+1)}>Retry</button>
      {(limits.skew||limits.hodo) && <button onClick={()=>setLimits({})}>Retry full view</button>}</div>}
    {busy && !data && <div role="status">Drawing soundings…</div>}
    {data && data.sizes.length===points.length && <div className="snd-results" data-display={display}>
      <div hidden={display==="Parameters"} inert={busy}>
        <Chart parcel={parcel} data={data} limits={limits} change={setLimits} last={lastPlot}/>
      </div>
      {busy ? <div role="status">Updating soundings…</div> : <div hidden={display==="Plots"}>
        <div className="bar">
          <label><input type="checkbox" checked={common} onChange={e=>setCommon(e.target.checked)}/>
            Only LCL, LFC, shear and SRH</label>
        </div>
        <div className="snd-scroll snd-table" tabIndex={0} role="region" aria-label="Sounding parameters">
          <table><thead><tr><th scope="col">Parameter</th>
            {points.map((_,i)=><th scope="col" style={{color:sampleColors[i]}} key={i}>#{i+1}</th>)}
            {base && <th scope="col">Base</th>}
            <th scope="col">Units</th></tr></thead>
            <tbody>{parameterRows(data,pressure,common).map(([name,...cells])=>
              cells.length===1 ? <tr key={name}><th colSpan={points.length+2+Number(base)}>{name}</th></tr> :
              <tr key={name}><th scope="row">{name}</th>
                {cells.map((v,i)=><td key={i}>{v}</td>)}</tr>)}</tbody>
          </table>
        </div>
      </div>}
    </div>}
  </aside>;
}
