import {useEffect,useMemo,useRef,useState} from "react";
import type {MapQuery,ParcelRule,ParcelSet,RunInfo,Selections} from "../shared/api";
import {validRule,validSet} from "./explore";
import {displayOf,heights,held,history,merge,parcelFrames,parcelSamples,paths,quartiles,request,series,setKey,SWATCHES,tendency,type History,type ParcelDisplay} from "../shared/parcelData";

type Pick = Omit<ParcelRule,"x"|"y">;

export function useParcels(run:RunInfo,q:MapQuery,shown:MapQuery|null,update:React.Dispatch<React.SetStateAction<MapQuery>>) {
  const [direction,play]=useState(0);
  const [cursor,seek]=useState<{model:number;time:number}>();
  const [pick,arm]=useState<Pick & {candidates?:number[]}>();
  const [busy,wait]=useState(false);
  const [error,report]=useState("");
  const [previous,remember]=useState<Selections|null>();
  const [attempt,retryHistory]=useState(0);
  const [loaded,load]=useState<{source:string;key:string;data:History}>();
  const [individual,inspect]=useState(-1);
  const job=useRef<AbortController|null>(null);
  const [preview,show]=useState<ParcelSet>();
  const sets=q.parcels, current=sets?.sets[sets.active], active=preview??current;
  const activeKey=setKey(active);
  const data=loaded && loaded.source===run.source && loaded.key===activeKey ? loaded.data : undefined;
  useEffect(()=>{
    const controller=new AbortController();
    job.current=controller;
    arm(undefined); report(""); inspect(-1); wait(false);
    if (active) {
      wait(true);
      history(run.source,active,controller.signal).then(data=>{
        if (!controller.signal.aborted) load({source:run.source,key:activeKey,data});
      }).catch(e=>{if (!controller.signal.aborted) report(e.message);})
        .finally(()=>{if (!controller.signal.aborted) wait(false);});
    } else load(undefined);
    return ()=>controller.abort();
  },[run.source,activeKey,attempt]);
  // Sets compared beside the active one: their own histories, by exact membership.
  const compared=preview?[]:(sets?.sets??[]).map((set,slot)=>({set,slot}))
    .filter(({set,slot})=>slot!==sets!.active && displayOf(set).compare && !displayOf(set).hidden);
  const comparedKey=compared.map(c=>setKey(c.set)).join(";");
  const [others,keep]=useState<Record<string,History>>({});
  const [otherError,reportOther]=useState("");
  useEffect(()=>{
    const ctrl=new AbortController();
    reportOther("");
    const wanted=new Map(compared.map(c=>[setKey(c.set),c.set]));
    keep(o=>Object.fromEntries(Object.entries(o).filter(([k])=>wanted.has(k))));
    for(const [key,set] of wanted) {
      if(others[key]) continue;
      history(run.source,set,ctrl.signal).then(h=>{if(!ctrl.signal.aborted) keep(o=>({...o,[key]:h}));})
        .catch(e=>{if(!ctrl.signal.aborted) reportOther(set.name+": "+e.message);});
    }
    return ()=>ctrl.abort();
  },[run.source,comparedKey]);
  useEffect(()=>keep({}),[run.source]);
  useEffect(()=>{
    if (cursor && (cursor.model!==q.t || !active)) seek(undefined);
  },[q.t,cursor,active]);
  const drawn=useRef<{model:number;time:number}>(undefined); // (the parcel time on the displayed output)
  const samples=parcelSamples(cursor,shown?.t,q.t,drawn.current?.model===shown?.t?drawn.current?.time:undefined);
  const sample=shown?samples[shown.t]:undefined;
  drawn.current=shown && sample!==undefined?{model:shown.t,time:sample}:undefined;
  const first=data ? data.times.findIndex(t=>t>=run.times[0]) : -1;
  function jump(i:number) {
    if(!data || i<0 || i>=data.times.length) return;
    jumpTime(data.times[i]);
  }
  function jumpTime(time:number) {
    const model=held(run.times,time);
    if(model<0) return;
    seek({model,time});
    if(model!==q.t) update({...q,t:model});
  }
  const slot=sets?.active??0, look=displayOf(preview?undefined:current);
  const color=look.hidden?"hidden":String(look.color);
  const at=sample??(shown?run.times[shown.t]:undefined);
  const frameAt=useMemo(()=>parcelFrames(run.times,samples,data,(at,ti)=>{
    const parts=[];
    if(data && ti>=0 && !look.hidden)
      parts.push({slot,paths:paths(data,ti,individual,look.color==="height"?undefined:look.color)});
    for(const {set,slot:other} of compared) {
      const h=others[setKey(set)], d=displayOf(set);
      const i=h?held(h.times,at):-1;
      if(h && i>=0) parts.push({slot:other,paths:paths(h,i,-1,d.color==="height"?undefined:d.color)});
    }
    return merge(parts);
  }),[run.times,shown,sample,cursor,data,individual,color,slot,others,sets,preview]);
  const frame=shown?frameAt(shown.t):undefined;
  const ti=frame?.ti??-1, geometry=frame?.geometry;
  /** Restyle one set in place: saved with its exact IDs, never refetched (setKey). */
  function restyle(index:number, change:Partial<ParcelDisplay>) {
    update(q=>{
      const list=q.parcels?.sets; if(!list?.[index]) return q;
      const next={...displayOf(list[index]),...change};
      if(!next.hidden) delete next.hidden;
      if(!next.compare) delete next.compare;
      return {...q,parcels:{...q.parcels!,sets:list.map((s,i)=>i===index?{...s,display:next} as ParcelSet:s)}};
    });
  }
  function commit(next?:Selections) {
    show(undefined);
    remember(sets??null);
    update(current=>({...current,parcels:next}));
  }
  function apply(set:ParcelSet,add=false) {
    const list=sets?.sets.slice()??[];
    const index=add?list.length:sets?.active??0;
    // (an updated set keeps its look; a new one starts by height)
    const kept=add?undefined:(list[index] as {display?:unknown}|undefined)?.display;
    list[index]=add?{...set,name:"Set "+(index+1)}:kept && !("display" in set)?{...set,display:kept} as ParcelSet:set;
    commit({sets:list,active:index});
  }
  async function select(rule:ParcelRule | Pick, candidates?:number[], output=shown?.t) {
    if (!shown || busy || !job.current) return;
    const {signal}=job.current;
    arm(undefined); wait(true); report("");
    try {
      const result=await (await request("select",{...rule,candidates,source:run.source,t:output,sample:output===shown.t?sample:undefined},signal)).json();
      if (signal.aborted) return;
      const set={...result,rule:candidates || !("x" in rule)?undefined:rule as ParcelRule,name:current?.name??"Set 1"};
      const model=held(run.times,set.time);
      if(model>=0) {
        seek({model,time:set.time});
        update(q=>({...q,t:model}));
      }
      if(current) show(set);
      else apply(set);
    } catch(e) { if (!signal.aborted) report(String(e)); }
    finally { if (!signal.aborted) wait(false); }
  }
  function click(x:number,y:number,output:number) {
    if(pick) {
      const {candidates,...criteria}=pick;
      return select({...criteria,x,y},candidates,output);
    }
  }
  const histories=[...(data && !look.hidden?[data]:[]),...compared.map(c=>others[setKey(c.set)]).filter(Boolean)];
  return {histories,at,jumpTime,retryHistory:()=>retryHistory(n=>n+1),color,restyle,otherError,compared:compared.map(c=>c.slot),activeKey,
    setColor:(value:string)=>restyle(slot,value==="hidden"?{hidden:true}:{hidden:false,color:value==="height"?"height":Number(value)}),
    modelTime:shown && run.times[shown.t],
    direction,play,run,preview,show,apply,select,active,sets,first,jump,arm,pick,click,busy,error,previous,commit,individual,inspect,data,ti,geometry,frameAt,
    undo:()=>{update({...q,parcels:previous??undefined}); remember(undefined);},
    reset:()=>{show(undefined);seek(undefined);arm(undefined);remember(undefined);}};
}

function Plot({data,ti,individual,source,selected}:{data:History;ti:number;individual:number;source:string;selected:number}) {
  const [field,choose]=useState(data.arr.z_agl?"z_agl":"z");
  const [integrated,integrate]=useState(false);
  const [attempt,retry]=useState(0);
  const [result,setResult]=useState<{data:History;term:string;anchor?:number;values?:Float32Array;error?:string}>();
  const [median,setMedian]=useState(false);
  const budget=data.budget?.[field];
  const term=budget || data.terms?.[field]?field:"";
  const anchor=integrated?selected:undefined;
  useEffect(()=>{
    if(!term) {setResult(undefined);return;}
    const ctrl=new AbortController();
    tendency(source,data,term,anchor,ctrl.signal).then(values=>{
      if(!ctrl.signal.aborted) setResult({data,term,anchor,values});
    }).catch(e=>{if(!ctrl.signal.aborted) setResult({data,term,anchor,error:String(e)});});
    return ()=>ctrl.abort();
  },[source,data,term,anchor,attempt]);
  const ready=result?.data===data && result.term===term && result.anchor===anchor?result:undefined;
  const name=term || (data.arr[field]?field:"z");
  const units=budget?(integrated?"m/s":"m/s²"):term?(integrated?"s⁻¹":"s⁻²"):data.units[name];
  const bands=median && individual<0;
  const lines=useMemo(()=>{
    if(term && !ready?.values) return [[]];
    const h=term?{...data,arr:{[term]:ready!.values!}}:data;
    return bands?quartiles(h,name):[series(h,name,individual)];
  },[data,name,individual,term,ready,bands]);
  const values=lines[bands?1:0]??[], times=data.times;
  const x=(i:number)=>300*(times[i]-times[0])/(times[times.length-1]-times[0]||1);
  const {lo,hi,curves}=useMemo(()=>{
    let lo=Infinity,hi=-Infinity;
    for(const line of lines) for(const v of line) if(Number.isFinite(v)){lo=Math.min(lo,v);hi=Math.max(hi,v);}
    const curves=lines.map(line=>line.map((v,i)=>Number.isFinite(v)?
      (Number.isFinite(line[i-1])?"L":"M")+x(i)+","+(76-72*(v-lo)/(hi-lo||1)):"").join(" "));
    return {lo,hi,curves};
  },[lines]);
  return <>
    <label>Inspect<select value={name} onChange={e=>choose(e.target.value)}>
      {Object.keys(data.units).map(k=><option key={k} value={k}>{k} · {data.units[k]}</option>)}
      {!!Object.keys(data.budget??{}).length && <optgroup label="Vertical velocity budget">
        {Object.entries(data.budget!).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </optgroup>}
      {!!Object.keys(data.terms??{}).length && <optgroup label="Vorticity tendencies">
        {Object.entries(data.terms!).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </optgroup>}
    </select></label>
    {term && <>
      <label><input type="checkbox" checked={integrated} onChange={e=>integrate(e.target.checked)}/>
        Integrate from selection ({selected} s)</label>
      {!ready && <span role="status">Loading tendency…</span>}
      {ready?.error && <span role="alert">{ready.error} <button onClick={()=>{setResult(undefined);retry(n=>n+1);}}>Retry tendency</button></span>}
    </>}
    {individual<0 && <label><input type="checkbox" checked={median} onChange={e=>setMedian(e.target.checked)}/>
      Median with dashed 25th and 75th percentiles</label>}
    <span>{bands?"Median":individual<0?"Valid mean":"Value"} · {Number.isFinite(values[ti])?+values[ti].toPrecision(5):"—"} {units}</span>
    {Number.isFinite(lo) && <div className="parcelPlot">
      <span>{+hi.toPrecision(4)}</span>
      <svg viewBox="0 0 300 80" role="img" aria-label={name+" over parcel time"}>
        {curves.map((line,i)=><path key={i} d={line} stroke="var(--cyan)" fill="none"
          strokeDasharray={bands && i!==1?"3 2":undefined} strokeWidth="1.5"/>)}
        {ti>=0 && <line x1={x(ti)} x2={x(ti)} y2="80" stroke="white"/>}
      </svg>
      <span>{+lo.toPrecision(4)} · {times[0]}–{times[times.length-1]} s</span>
    </div>}
  </>;
}

export function Parcels({p,start,disabled,stop}:{stop:boolean;p:ReturnType<typeof useParcels>;start:()=>void;disabled:boolean}) {
  const {sets,active,data}=p;
  const [open,setOpen]=useState(false);
  const [choices,setChoices]=useState<{units:Record<string,string>;limit:number}>();
  const [choiceError,setChoiceError]=useState("");
  useEffect(()=>{
    setChoices(undefined);
    if(!open) return;
    const ctrl=new AbortController();
    setChoiceError("");
    fetch("api/parcels/choices?"+new URLSearchParams({source_id:p.run.source}),{signal:ctrl.signal})
      .then(async response=>{
        const result=await response.json();
        if(!response.ok) throw new Error(result.detail);
        if(!ctrl.signal.aborted) setChoices(result);
      }).catch(e=>{if(!ctrl.signal.aborted) setChoiceError(String(e));});
    return ()=>ctrl.abort();
  },[open,p.run.source]);
  const [shape,setShape]=useState(active?.rule?.shape??"disc");
  useEffect(()=>setShape(active?.rule?.shape??"disc"),[p.activeKey]);
  const [filters,setFilters]=useState<string[]>([]);
  const {direction,play}=p;
  useEffect(()=>{
    if(!direction || !data || stop) return;
    const next=Math.max(p.first,p.ti+direction);
    if(next===p.ti || next>=data.times.length || (direction<0 && p.ti<=p.first)) {play(0);return;}
    if(disabled) return;
    const timer=setTimeout(()=>p.jump(next),180);
    return ()=>clearTimeout(timer);
  },[direction,data,p.ti,disabled,p.first,stop]);
  useEffect(()=>{if(stop) play(0);},[stop]);
  useEffect(()=>{play(0);setFilters(active?.rule?.where.map(c=>c.var)??[]);},[p.activeKey]);
  return <details className="parcels" onToggle={e=>{
    setOpen(e.currentTarget.open);
    if(!e.currentTarget.open){play(0);p.arm(undefined);p.show(undefined);}
  }}>
    <summary>Native parcels {active && "· "+active.name+" · "+active.ids.length+" IDs"}</summary>
    {choiceError && <span role="alert">{choiceError}</span>}
    {!p.preview && <form key={JSON.stringify(active?.rule)} onSubmit={e=>{
      e.preventDefault();
      if(p.pick){p.arm(undefined);return;}
      const form=new FormData(e.currentTarget);
      play(0); start();
      const bound=(key:string)=>form.get(key)===""?null:Number(form.get(key));
      const criteria:Pick={shape:form.get("shape") as Pick["shape"],half_y:Number(form.get("half_y")??5),
        center_z:Number(form.get("center_z")??2),first:form.has("first"),sampling:form.get("sampling") as Pick["sampling"],
        seed:Number(form.get("seed")),radius:Number(form.get("radius")),bottom:Number(form.get("bottom")),top:Number(form.get("top")),
        cap:Number(form.get("cap")),where:filters.map((v,i)=>({var:v,min:bound("min"+i),max:bound("max"+i)}))};
      const action=(e.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
      if(active && action==="refine") void p.select(criteria,active.ids);
      else if(active && action==="within") p.arm({...criteria,candidates:active.ids});
      else if(active?.rule && action==="repeat") {
        void p.select({...criteria,x:active.rule.x,y:active.rule.y});
      } else p.arm(criteria);
    }}>
      <details key={active?.name} open={!active}><summary>Selection geometry · {shape}</summary>
      <label>Map shape<select name="shape" value={shape} onChange={e=>setShape(e.target.value as typeof shape)}>
        <option value="disc">Disc</option><option value="sphere">Sphere</option><option value="box">Box</option>
      </select></label>
      <label>Radius or box half-width (km)<input type="number" name="radius" required min=".001" step="any" defaultValue={active?.rule?.radius??5}/></label>
      <label hidden={shape!=="box"}>Box half-height in y (km)<input type="number" name="half_y" disabled={shape!=="box"} required min=".001" step="any" defaultValue={active?.rule?.half_y??5}/></label>
      <label hidden={shape!=="sphere"}>Sphere center z (km)<input type="number" name="center_z" disabled={shape!=="sphere"} required step="any" defaultValue={active?.rule?.center_z??2}/></label>
      <label><input type="checkbox" name="first" defaultChecked={active?.rule?.first}/>Use first native sample instead of displayed time</label>
      </details>
      <details><summary>Selection filters</summary>
        <label>Sampling<select name="sampling" defaultValue={active?.rule?.sampling??"stride"}>
          <option value="stride">Evenly spaced IDs</option><option value="random">Random</option>
        </select></label>
        <label>Random seed<input type="number" name="seed" required min="0" max="4294967295" defaultValue={active?.rule?.seed??0}/></label>
        <label>Min z (km)<input type="number" name="bottom" required step="any" defaultValue={active?.rule?.bottom??0}/></label>
        <label>Max z (km)<input type="number" name="top" required step="any" defaultValue={active?.rule?.top??15}/></label>
        <label>Sample limit (0 = all)<input type="number" name="cap" required min="0" max="10000" defaultValue={active?.rule?.cap??100}/></label>
        {choices && <small>Full history supports up to {choices.limit} IDs. Larger matches require sampling.</small>}
        {filters.map((v,i)=><div key={v}>
          <label>{v} {choices?.units[v]} min<input name={"min"+i} type="number" step="any" defaultValue={active?.rule?.where.find(c=>c.var===v)?.min??""}/></label>
          <label>{v} max<input name={"max"+i} type="number" step="any" defaultValue={active?.rule?.where.find(c=>c.var===v)?.max??""}/></label>
          <button type="button" onClick={()=>setFilters(filters.filter(k=>k!==v))}>Remove {v}</button>
        </div>)}
        <select aria-label="Add parcel filter" disabled={!choices||filters.length>=8} value="" onChange={e=>setFilters([...filters,e.target.value])}>
          <option disabled value="">Add filter…</option>
          {Object.entries(choices?.units??{}).filter(([k])=>!filters.includes(k)).map(([k,u])=><option key={k} value={k}>{k} {u}</option>)}
        </select>
      </details>
      {active && !p.pick && <>
        <button disabled={disabled||p.busy} value="refine">Refine active IDs with filters only</button>
        <button disabled={disabled||p.busy} value="within">Pick within active IDs</button>
      </>}
      {active?.rule && !p.pick && <button disabled={disabled||p.busy} value="repeat">Search all at same point</button>}
      <button disabled={disabled||p.busy}>{p.pick?"Cancel pick":active?"Search all near point":"Select near point"}</button>
    </form>}
    {p.preview && <div>
      <strong>Preview for {sets?.sets[sets.active].name} · {p.preview.ids.length} parcels at {p.preview.time} s</strong>
      <button disabled={!data} onClick={()=>p.apply(p.preview!)}>Update set</button>
      <button disabled={!data} onClick={()=>p.apply(p.preview!,true)}>Add as new</button>
      <button onClick={()=>p.show(undefined)}>Discard preview</button>
    </div>}
    {!p.preview && !p.pick && <Library p={p} disabled={disabled||p.busy} start={()=>{play(0);start();}}/>}
    {p.busy && <span role="status">Reading native parcels…</span>}
    {p.error && <span role="alert">{p.error} {active && !data && <button onClick={p.retryHistory}>Retry history</button>}</span>}
    {sets && active && <>
      <select disabled={!!p.preview||p.busy} aria-label="Active parcel set" value={sets.active} onChange={e=>p.commit({...sets,active:Number(e.target.value)})}>
        {sets.sets.map((s,i)=><option key={i} value={i}>{s.name}</option>)}
      </select>
      <span>{active.ids.length} of {active.matched} matches at {active.time} s</span>
      {data && <>
        <label>Active set display (saved with the set)<select value={p.color} onChange={e=>p.setColor(e.target.value)}>
          <option value="height">Color by height</option><option value="hidden">Hide trajectories</option>
          {SWATCHES.map((label,i)=><option key={i} value={i}>{label}</option>)}
        </select></label>
        {sets.sets.length>1 && <fieldset aria-label="Compare sets"><legend>Draw beside {active.name}</legend>
          {sets.sets.map((s,i)=>i===sets.active?null:<label key={i}>
            <input type="checkbox" checked={!!displayOf(s).compare} disabled={!!p.preview}
              onChange={e=>p.restyle(i,{compare:e.target.checked,hidden:false,
                ...e.target.checked && displayOf(s).color==="height"?{color:i%SWATCHES.length}:{}})}/>
            {s.name} · {s.ids.length} IDs · {displayOf(s).color==="height"?"by height":SWATCHES[displayOf(s).color as number]}
          </label>)}
          <small>Compared sets follow the same parcel time (Hold). Hover or click a head for its set and ID.</small>
          {p.otherError && <span role="alert">{p.otherError}</span>}
        </fieldset>}
        {p.color==="height" && <div>Height {p.geometry?.agl?"AGL ":""}(km)
          <div style={{display:"flex"}}>{["<0.5","0.5+","1+","2+","4+","8+","12+"].map((v,i)=>
            <span key={v} style={{flex:1,textAlign:"center",borderTop:"6px solid "+heights[i]}}>{v}</span>)}</div>
        </div>}
        {p.first>=0 && <div className="parcelTime">
          <button disabled={disabled&&!direction} onClick={()=>{start();play(direction?0:-1);}}>{direction?"Pause":"Play backward"}</button>
          {!direction && <button disabled={disabled} onClick={()=>{start();play(1);}}>Play forward</button>}
          <button disabled={disabled||data.times[p.ti]===active.time||!data.times.includes(active.time)}
            onClick={()=>{play(0);start();p.jump(data.times.indexOf(active.time));}}>Return to selection time</button>
          <span>Model {p.modelTime} s · Parcel time · {p.ti<0?"—":data.times[p.ti]+" s"}</span>
          <div>
            <button disabled={disabled||p.ti<=p.first} aria-label="Previous parcel time"
              onClick={()=>{play(0);start();p.jump(p.ti-1);}}>◀</button>
            <input type="range" aria-label="Parcel time" min={p.first} max={data.times.length-1}
              value={Math.max(p.first,p.ti)} onChange={e=>{play(0);start();p.jump(e.target.valueAsNumber);}}/>
            <button disabled={disabled||p.ti>=data.times.length-1} aria-label="Next parcel time"
              onClick={()=>{play(0);start();p.jump(Math.max(p.first,p.ti+1));}}>▶</button>
          </div>
        </div>}
        <select aria-label="Parcel ID" value={p.individual} onChange={e=>p.inspect(Number(e.target.value))}>
          <option value="-1">Population</option>
          {data.ids.map((id,i)=><option key={id} value={i}>ID {id} (zero-based)</option>)}
        </select>
        <Plot data={data} ti={p.ti} individual={p.individual} source={p.run.source} selected={active.time}/>
        <ParcelExport source={p.run.source} set={active} until={p.modelTime??undefined} variables={Object.keys(choices?.units??{})}/>
      </>}
      {!p.preview && <button onClick={()=>p.commit()}>Clear sets</button>}
    </>}
    {!p.preview && p.previous!==undefined && <button onClick={p.undo}>Undo selection</button>}
  </details>;
}

type LibraryItem={name:string;set:ParcelSet}|{name:string;rule:ParcelRule};
function Library({p,disabled,start}:{p:ReturnType<typeof useParcels>;disabled:boolean;start:()=>void}) {
  const key="atmo3d.parcels."+JSON.stringify([p.run.model,p.run.path]);
  const [items,change]=useState<LibraryItem[]|null>(()=>{
    try {
      const saved=JSON.parse(localStorage.getItem(key)??"[]");
      if(Array.isArray(saved) && saved.every(item=>item && typeof item.name==="string" &&
        ("set" in item?validSet(item.set):validRule(item.rule)))) return saved;
    } catch {return null;}
    return null;
  });
  const [draft,edit]=useState("");
  const [error,fail]=useState("");
  const [kept,keep]=useState("");
  if(!items) return <span>Saved selections unavailable in this browser.</span>;
  const name=draft.trim(), duplicate=items.some(item=>item.name===name);
  function store(next:LibraryItem[]) {
    try {
      localStorage.setItem(key,JSON.stringify(next));
      change(next);edit("");fail("");
    } catch {fail("Could not save in this browser.");}
  }
  // On the server's disk, where Figures and atmo3d export --parcels find the run's sets.
  async function toDisk(overwrite=false):Promise<void> {
    fail("");keep("");
    try {
      const response=await fetch("api/parcels/save",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({source:p.run.source,ids:p.active!.ids,name,overwrite})});
      const result=await response.json();
      if(response.status===409 && result.detail?.exists) {
        if(confirm(result.detail.exists+" exists. Replace it?")) await toDisk(true);
        return;
      }
      if(!response.ok) throw new Error(typeof result.detail==="string"?result.detail:"Could not save the set");
      keep(result.path);
    } catch(e) {fail(e instanceof Error?e.message:String(e));}
  }
  if(!items.length && !p.active) return null;
  return <details>
    <summary>Saved selections &amp; recipes ({items.length})</summary>
    {p.active && <>
      <input aria-label="Parcel selection name" placeholder="Name" value={draft} maxLength={64} onChange={e=>edit(e.target.value)}/>
      {duplicate && <span>Name already in use.</span>}
      <button disabled={!name||duplicate||!p.data} onClick={()=>store([...items,{name,set:{...p.active!,name}}])}>Save selection</button>
      {p.active.rule && <button disabled={!name||duplicate} onClick={()=>store([...items,{name,rule:p.active!.rule!}])}>Save as recipe</button>}
      <button disabled={!name||!p.data} title="Writes the set's IDs on the machine running atmo3d, for Figures and atmo3d export --parcels"
        onClick={()=>void toDisk()}>Save for this run</button>
      {kept && <small role="status">Saved to <code>{kept}</code></small>}
    </>}
    <p>Selections and recipes stay in this browser. <b>Save for this run</b> writes the set to disk for Figures and
      {" "}<code>atmo3d export --parcels</code>. Selections keep exact IDs. Recipes repeat the search at the displayed or first sample. Refined sets keep exact IDs only.</p>
    {items.map(item=><div key={item.name}>
      <button disabled={disabled} onClick={()=>{
        start();
        if("set" in item) p.apply(item.set);
        else void p.select(item.rule);
      }}>{"set" in item?"Load "+item.name+" · "+item.set.ids.length+" IDs":"Run "+item.name}</button>
      <button aria-label={"Forget "+item.name} onClick={()=>{
        if(confirm("Forget "+item.name+" from this browser?")) store(items.filter(other=>other!==item));
      }}>×</button>
    </div>)}
    {error && <span role="alert">{error}</span>}
  </details>;
}

type Written={path:string;format:string;parcels:number;times:number};
/** The active set's trajectories written to a file on the server (v2's parcel export), beside
 * the run's saved parcel sets: netCDF (time, parcel) or CSV rows. */
function ParcelExport({source,set,until,variables}:{source:string;set:ParcelSet;until?:number;variables:string[]}) {
  const [format,setFormat]=useState<"nc"|"csv">("nc");
  const [upTo,setUpTo]=useState(false);
  const [every,setEvery]=useState(1);
  const [all,setAll]=useState(true);
  const [chosen,choose]=useState<string[]>([]);
  const [state,setState]=useState<{busy?:boolean;done?:Written;error?:string}>({});
  const stop=useRef<AbortController>(undefined);
  useEffect(()=>()=>stop.current?.abort(),[]);
  async function write(overwrite=false) {
    stop.current?.abort();
    const ctrl=stop.current=new AbortController();
    setState({busy:true});
    try {
      const response=await fetch("api/parcels/export",{method:"POST",signal:ctrl.signal,headers:{"Content-Type":"application/json"},
        body:JSON.stringify({source,ids:set.ids,name:set.name,format,every,overwrite,
          until:upTo && until!==undefined?until:null,variables:all?null:chosen})});
      const result=await response.json();
      if(response.status===409 && result.detail?.exists) {
        setState({});
        if(confirm(result.detail.exists+" exists. Replace it?")) await write(true);
        return;
      }
      if(!response.ok) throw new Error(typeof result.detail==="string"?result.detail:"Export refused");
      setState({done:result});
    } catch(e) {
      setState(ctrl.signal.aborted?{error:"Export stopped."}:{error:e instanceof Error?e.message:String(e)});
    }
  }
  return <details className="parcel-export"><summary>Export trajectories · {set.name}</summary>
    <label>Format<select value={format} onChange={e=>setFormat(e.target.value as "nc"|"csv")}>
      <option value="nc">netCDF (time × parcel, as CM1 writes)</option><option value="csv">CSV (a row per parcel and time)</option>
    </select></label>
    <label>Times<select value={upTo?"until":"all"} onChange={e=>setUpTo(e.target.value==="until")}>
      <option value="all">All parcel times</option><option value="until" disabled={until===undefined}>Up to the shown output{until!==undefined?" ("+until+" s)":""}</option>
    </select></label>
    <label>Every n-th time<input type="number" min={1} value={every} onChange={e=>setEvery(Math.max(1,Math.trunc(e.target.valueAsNumber)||1))}/></label>
    <label><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/>Every variable of the parcel output (x, y, z always)</label>
    {!all && <select multiple aria-label="Variables to export" size={Math.min(8,Math.max(3,variables.length))} value={chosen}
      onChange={e=>choose([...e.target.selectedOptions].map(o=>o.value))}>
      {variables.map(v=><option key={v} value={v}>{v}</option>)}
    </select>}
    <div>
      <button disabled={state.busy||(!all&&!chosen.length)} onClick={()=>void write()}>{state.busy?"Writing…":"Write file"}</button>
      {state.busy && <button onClick={()=>stop.current?.abort()}>Stop</button>}
    </div>
    <small>{set.ids.length} parcels. The file is written on the machine running atmo3d, in the exports folder (atmo3d settings).</small>
    {state.done && <small role="status">Wrote {state.done.parcels} parcels × {state.done.times} times to <code>{state.done.path}</code></small>}
    {state.error && <span role="alert">{state.error}</span>}
  </details>;
}
