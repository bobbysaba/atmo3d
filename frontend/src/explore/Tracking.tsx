import {download} from "../shared/api";
import {useEffect, useRef, useState} from "react";
import {FieldPicker} from "../shared/FieldPicker";
import type {Ensemble,MapQuery,RunInfo} from "../shared/api";

type Fix = {x:number; y:number; source:"manual"|"auto"|"loaded"; motion?:[number,number]};
export type Track = Record<number, Fix>;
export function relativeLine(q:MapQuery,track:Track,extent:RunInfo["extent"]):MapQuery["line"] {
  if(!q.relative || !q.line) return q.line;
  const fix=track[q.t];
  if(!fix) return;
  const [x,y]=q.relative.origin, dx=fix.x-x, dy=fix.y-y;
  const [a,b,c,d]=q.line, [west,east,south,north]=extent;
  if(Math.min(a,c)+dx<west || Math.max(a,c)+dx>east ||
     Math.min(b,d)+dy<south || Math.max(b,d)+dy>north) return;
  return [a+dx,b+dy,c+dx,d+dy];
}

export type Line=NonNullable<MapQuery["line"]>;

/** The line with one end (0: A, 2: B) at a point, kept inside the grid. */
export function moveEnd(line:Line,i:number,[x,y]:[number,number],[west,east,south,north]:Line):Line {
  const end=[Math.min(Math.max(x,west),east),Math.min(Math.max(y,south),north)];
  return (i ? [line[0],line[1],...end] : [...end,line[2],line[3]]) as Line;
}

/** The query with its section moved on the map; a storm-following section keeps following. */
export function moveLine(q:MapQuery,from:Line,to:Line):MapQuery {
  if(!q.line || (to[0]===to[2] && to[1]===to[3])) return q;
  return {...q,line:q.relative ? q.line.map((v,j)=>v+to[j]-from[j]) as Line : to};
}

export function centered(view:NonNullable<MapQuery["view"]>,fix:Fix|undefined,offset?:[number,number]):NonNullable<MapQuery["view"]> {
  if(!fix || !offset) return view;
  const [a,b,c,d]=view, x=fix.x+offset[0], y=fix.y+offset[1];
  return [x-(b-a)/2,x+(b-a)/2,y-(d-c)/2,y+(d-c)/2];
}

type MemberSearch={group:Ensemble;apply:(id:string,summary:string[])=>void};
type History = {past:Track[]; current:Track; future:Track[]};
const empty:History = {past:[],current:{},future:[]};

export function useTracking(run:RunInfo) {
  const [storms,setStorms]=useState([empty]);
  const [index,select]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [advance,setAdvance]=useState(false);
  const [following,follow]=useState(false);
  const request=useRef<AbortController | null>(null);
  useEffect(()=>{
    setStorms([empty]); select(0); follow(false); setError(""); setBusy(false);
    return ()=>{request.current?.abort(); request.current=null;};
  },[run.source]);
  const {past,current,future}=storms[index];
  function update(history:History) {
    setStorms(storms.map((item,i)=>i===index?history:item));
    setError("");
  }
  async function edit(t:number, action:"place"|"delete"|"track"|"import"|"csv"|"txt"|"smooth", options:object={},members?:MemberSearch,file?:File) {
    if(request.current) return;
    const controller=new AbortController();
    request.current=controller;
    setBusy(true); setError("");
    try {
      if(file) {
        if(file.size>4000000) throw new Error("Track files must be 4 MB or smaller");
        options={...options,text:await file.text()};
      }
      const body=members?{source:run.source,ensemble_id:members.group.id,events:members.group.events,
        point:current[t],t,...options}:{source:run.source,fixes:current,t,action,...options};
      const response=await fetch(members?"api/ensemble/track":"api/track",{method:"POST",signal:controller.signal,
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify(body)});
      const result=await response.json();
      if(!response.ok) throw new Error(typeof result.detail==="string"?result.detail:"Check tracking settings");
      if(controller.signal.aborted) return;
      if(members) members.apply(result.id,result.summary);
      else if(action==="csv"||action==="txt")
        download("storm-"+(index+1)+"."+action,new Blob([result.text],{type:action==="csv"?"text/csv":"text/plain"}));
      else if(action==="smooth"||action==="import") {
        setStorms([...storms,{...empty,current:result}]);
        select(storms.length);
      }
      else update({past:[...past.slice(-29),current],current:result,future:[]});
      return true;
    } catch(e) {
      if(!controller.signal.aborted) setError(String(e));
    } finally {
      if(request.current===controller) {request.current=null;setBusy(false);}
    }
  }
  const moving=storms.some(s=>Object.values(s.current).some(p=>p.motion)); // (two fixes side by side)
  return {storms,moving,advance,setAdvance,current,index,busy,error,following,follow,edit,
    save:()=>({following,active:index,tracks:storms.map(s=>s.current),times:run.times}),
    load:(saved?:{following?:boolean;active:number;tracks:Track[]})=>{
      request.current?.abort(); request.current=null;
      setBusy(false); setError(""); follow(saved?.following??false);
      setStorms(saved?saved.tracks.map(current=>({...empty,current})):[empty]);
      select(saved?.active??0);
    },
    undo:past.length?()=>update({past:past.slice(0,-1),current:past[past.length-1],future:[current,...future]}):undefined,
    redo:future.length?()=>update({past:[...past,current],current:future[0],future:future.slice(1)}):undefined,
    count:storms.length,choose:(i:number)=>{
      if(i===storms.length) setStorms([...storms,empty]);
      select(i); setError("");
    }};
}

export function Tracking({run,p,t,disabled,picking,pick,members}:{run:RunInfo;members?:MemberSearch;p:ReturnType<typeof useTracking>;
  t:number;disabled:boolean;picking:boolean;pick:()=>void}) {
  const [metric,setMetric]=useState(Object.values(run.track_metrics!)[0]??""); // (none: placed by hand only)
  const [field,chooseField]=useState(run.fields[0]?.name??"");
  const [centroid,setCentroid]=useState(false);
  const [whole,setWhole]=useState(false);
  const metrics=Object.values(run.track_metrics!);
  const fix=p.current[t], times=Object.keys(p.current).map(Number);
  return <details className="layer tracking">
    <summary>Storm tracking · Storm {p.index+1} · {times.length}/{run.times.length} fixes</summary>
    <small>{times.filter(i=>p.current[i].source==="manual").length} manual · {times.filter(i=>p.current[i].source==="auto").length} automatic · {times.filter(i=>p.current[i].source==="loaded").length} loaded</small>
    <small>Save Explore keeps tracks. Refresh or replacement clears the current tracks.</small>
    <fieldset disabled={p.busy||disabled}>
      <small>Editing {run.name} · {run.time_labels[t]} · {run.times.length-times.length} missing outputs</small>
      <select aria-label="Active storm" value={p.index} onChange={e=>p.choose(Number(e.target.value))}>
        {Array.from({length:p.count},(_,i)=><option key={i} value={i}>Storm {i+1}</option>)}
        <option value={p.count}>Add storm</option>
      </select>
      <details>
        <summary>Track files and position smoothing</summary>
        <form onSubmit={e=>{
          e.preventDefault();
          const data=new FormData(e.currentTarget);
          const file=data.get("file");
          if(file instanceof File) void p.edit(t,"import",{storm:String(data.get("storm")).trim()||null},undefined,file);
        }}>
          <label>CSV or whitespace table<input type="file" name="file" required/></label>
          <label>Storm name for multi-storm files<input name="storm"/></label>
          <button>Import as new storm</button>
        </form>
        <small>Use time_s or time_index with x_km and y_km on the grid, or x_ground_km and y_ground_km. Leave gaps out.</small>
        <button disabled={!times.length} onClick={()=>p.edit(t,"csv")}>Download CSV</button>
        <button disabled={!times.length} onClick={()=>p.edit(t,"txt")}>Download text</button>
        <button disabled={!times.some(i=>p.current[i-1]&&p.current[i+1])} onClick={()=>p.edit(t,"smooth")}>Smooth positions into new storm</button>
        <small>Each interior fix moves halfway toward the position interpolated from its neighbors. Endpoints and gaps stay fixed. The original storm stays available.</small>
      </details>
      <button aria-pressed={picking} onClick={pick}>{picking?"Cancel placement":"Place or move fix"}</button>
      <label><input type="checkbox" checked={p.advance} onChange={e=>p.setAdvance(e.target.checked)}/> Advance after placing a fix</label>
      <button disabled={!fix} onClick={()=>p.edit(t,"delete")}>Delete fix</button>
      <button disabled={!p.undo} onClick={p.undo}>Undo</button>
      <button disabled={!p.redo} onClick={p.redo}>Redo</button>
      <div>{fix ? fix.source+" · "+fix.x.toFixed(2)+", "+fix.y.toFixed(2)+" km":"No fix at this output"}</div>
      {picking && <small role="status">Click the storm center or drag the fix. Esc cancels.</small>}
      {fix && !fix.motion && <small>Ground motion unavailable at this fix. Place the storm at an output beside it too.</small>}
      {fix?.motion && <div>Ground u, v · {fix.motion.map(n=>n.toFixed(1)).join(", ")} m/s</div>}
      {!!times.length && <details><summary>Review fixes</summary>
        <div style={{maxHeight:"14rem",overflow:"auto"}} tabIndex={0}>
          {times.map((i,j)=><div key={i}>
            {j>0 && times[j-1]+1<i && <small>Gap · {i-times[j-1]-1} outputs</small>}
            <div>{run.time_labels[i]} · {p.current[i].source} · {p.current[i].x.toFixed(2)}, {p.current[i].y.toFixed(2)} km
              {!p.current[i].motion && " · no motion"}</div>
          </div>)}
        </div>
      </details>}
      <label><input type="checkbox" checked={p.following} onChange={e=>p.follow(e.target.checked)}/> Follow map 1 storm while zoomed · {p.following?"on":"off"}</label>
      {metrics.length>0 && <details open={!!fix}><summary>Automatic tracking</summary>
      <form onSubmit={e=>{
        e.preventDefault();
        const f=new FormData(e.currentTarget);
        const shared=(e.nativeEvent as SubmitEvent).submitter?.getAttribute("value")==="members";
        void p.edit(t,"track",{metric,field:f.get("field"),sense:f.get("sense")??"max",radius:whole?10:Number(f.get("radius")),smooth:Number(f.get("smooth")),
          kernel:f.get("kernel"),fix:centroid?"centroid":"peak",cutoff:Number(f.get("cutoff")??50),whole,snap:f.has("snap"),
          zkm:Number(f.get("zkm")),stop:f.get("stop")===""?null:Number(f.get("stop")),nearest:f.has("nearest"),
          start:Number(f.get("start")),end:Number(f.get("end"))},shared?members:undefined);
      }}>
        <select value={metric} onChange={e=>setMetric(e.target.value)} aria-label="Tracking metric">
          {Object.entries(run.track_metrics!).map(([name,value])=><option key={value} value={value}>{name}</option>)}
        </select>
        {metric==="field" && <>
          <input type="hidden" name="field" value={field}/>
          <FieldPicker fields={run.fields} title="Tracking" value={field} choose={chooseField}/>
          <select name="sense" aria-label="Track extreme">
            <option value="max">Maximum</option><option value="min">Minimum</option>
          </select>
        </>}
        <label>Height (km, except UH)<input name="zkm" required type="number" min="0" step="any" defaultValue="3"/></label>
        <label><input type="checkbox" checked={whole} onChange={e=>setWhole(e.target.checked)}/> Search whole domain at each step</label>
        <label hidden={whole}>Radius (km)<input name="radius" disabled={whole} required type="number" min="0.01" step="any" defaultValue="10"/></label>
        <label>Fix at<select value={centroid?"centroid":"peak"} onChange={e=>setCentroid(e.target.value==="centroid")}>
          <option value="peak">Peak</option><option value="centroid">Weighted centroid</option>
        </select></label>
        {centroid && <label>Centroid cutoff (%)<input name="cutoff" required type="number" min="1" max="99" step="any" defaultValue="50"/></label>}
        <label>Smoothing filter<select name="kernel">
          <option value="box">Box width</option><option value="gauss">Gaussian σ</option>
        </select></label>
        <label>Smoothing (km)<input name="smooth" required type="number" min="0" max="100" step="any" defaultValue="0"/></label>
        <label>Stop threshold<input name="stop" type="number" step="any" placeholder="None"/></label>
        <label hidden={whole}><input name="nearest" disabled={whole} type="checkbox" defaultChecked/> Prefer nearby core</label>
        {["start","end"].map((name,i)=><label key={name}>Inclusive {name}
          <select name={name} defaultValue={i?run.times.length-1:0}>
            {run.time_labels.map((label,j)=><option key={j} value={j}>{label}</option>)}
          </select></label>)}
        <label><input name="snap" type="checkbox"/> Snap seed on interval retrack</label>
        <small>Replaces all fixes in range from the displayed fix, clearing lost steps.</small>
        <button disabled={!fix}>Retrack interval</button>
        {members && <>
          <button disabled={!fix} value="members">Track ensemble from this fix</button>
          <small>Snap each member’s seed at the matched {members.group.events?"event-relative":"model"} time.
            Each member follows its own extreme. This replaces the composite alignment and leaves the active track unchanged.</small>
        </>}
      </form></details>}
      {fix && metrics.includes("w") && <Updraft key={[p.index,t,fix.x,fix.y].join("/")} run={run} t={t} point={fix}/>}
    </fieldset>
    {p.busy && <div role="status">Updating track…</div>}
    {p.error && <div role="alert">{p.error}</div>}
  </details>;
}

function Updraft({run,t,point}:{run:RunInfo;t:number;point:Fix}) {
  const [status,setStatus]=useState("");
  const [busy,setBusy]=useState(false);
  const request=useRef<AbortController|null>(null);
  useEffect(()=>()=>request.current?.abort(),[]);
  return <details><summary>Connected updraft · area or volume</summary><form onSubmit={async e=>{
    e.preventDefault();
    const f=new FormData(e.currentTarget);
    const volume=f.has("volume"),level=Number(f.get("level")),threshold=Number(f.get("threshold"));
    const controller=new AbortController();
    request.current=controller;
    setBusy(true); setStatus("Measuring…");
    try {
      const response=await fetch("api/updraft",{method:"POST",signal:controller.signal,
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify({source:run.source,t,point,level,threshold,volume})});
      const result=await response.json();
      if(!response.ok) throw new Error(typeof result.detail==="string"?result.detail:"Check updraft settings");
      if(controller.signal.aborted) return;
      const size=volume?result.volume.toFixed(2)+" km³ · "+result.base.toFixed(2)+"–"+result.top.toFixed(2)+" km AGL · depth "+(result.top-result.base).toFixed(2)+" km":
        result.area.toFixed(2)+" km²";
      setStatus("Level "+level+" · w ≥ "+threshold+" m/s · "+result.cells+" cells · "+size+" · peak "+result.peak.toFixed(2)+" m/s");
    } catch(e) {
      if(!controller.signal.aborted) setStatus(String(e));
    } finally {setBusy(false);}
  }}>
    <small>Measurement leaves the track unchanged. Cores joined aloft count as one 3D object.</small>
    <label>Seed level (zero-based)<input name="level" type="number" required min="0" max={run.nk-1} defaultValue="0"/></label>
    <label>w ≥ (m/s)<input name="threshold" type="number" required step="any" defaultValue="5"/></label>
    <label><input name="volume" type="checkbox"/> 3D volume instead of level area</label>
    <small>Includes all cells connected by faces to the fix, without a radius limit.</small>
    <button disabled={busy}>Measure updraft</button>
    <div role="status">{status}</div>
  </form></details>;
}

export function memberTrack(text:string) {
  const saved=JSON.parse(text);
  const storms=saved?.storms;
  const fixes=storms?.tracks?.[storms.active];
  if(saved?.atmo3d_explore!==1 || !Array.isArray(storms?.tracks) ||
    !Number.isInteger(storms.active) || !fixes || !Object.keys(fixes).length)
    throw new Error("Choose Explore files with a nonempty active storm track.");
  return {path:saved.path,model:saved.model,times:storms.times,fixes};
}

export function Composite({run,group,aligned,apply,paired}:{paired?:boolean;run:RunInfo;group:string;aligned?:string;
  apply:(id?:string)=>void}) {
  const [busy,setBusy]=useState(false);
  const [error,fail]=useState("");
  async function load(files:File[]) {
    if(!files.length) return;
    setBusy(true); fail("");
    try {
      const tracks=await Promise.all(files.map(async file=>memberTrack(await file.text())));
      const query=new URLSearchParams({source_id:run.source,[paired?"reference_id":"ensemble_id"]:group});
      const response=await fetch((paired?"api/reference/tracks?":"api/ensemble/tracks?")+query,{method:"POST",
        headers:{"Content-Type":"application/json"},body:JSON.stringify(tracks)});
      const result=await response.json();
      if(!response.ok) throw new Error(typeof result.detail==="string"?result.detail:"Invalid saved track data");
      apply(result.id);
    } catch(e) {fail(String(e));}
    finally {setBusy(false);}
  }
  return <details>
    <summary>{paired?(aligned?"B aligned to A’s storm":"Align B to A’s storm"):aligned?"Storm-centered fill":"Storm-centered composite"}</summary>
    {paired?<small>Load one saved Explore JSON per distinct run. B’s fill shifts by whole cells to match A’s active storm.
      Missing fixes hide B and change. Regional statistics stay on native grids.</small>:<small>Choose saved Explore JSON files together, one per run including the current run.
      Each file’s active storm moves to the center cell by whole grid cells.
      Missing fixes are skipped. Loading files replaces the previous set.</small>}
    <label>{busy?"Loading tracks…":paired?"Load comparison tracks":"Load member tracks"}
      <input type="file" multiple accept=".json" disabled={busy} onChange={e=>{
        void load(Array.from(e.target.files??[])); e.target.value="";
      }}/>
    </label>
    {error && <span role="alert">{error}</span>}
    {aligned && <button disabled={busy} onClick={()=>{fail("");apply();}}>Return to model grid</button>}
  </details>;
}
