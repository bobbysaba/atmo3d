import {createPortal} from "react-dom";
import {Activity} from "./Activity";
import {TimeHeight} from "./TimeHeight";
import {Distribution,type Summary} from "./Distribution";
import {useEffect,useRef,useState} from "react";
import {download} from "../shared/api";
import type {Ensemble,MapQuery,RunInfo,Stream} from "../shared/api";
import {FieldPicker} from "../shared/FieldPicker";
import {Level} from "../shared/Level";
import {levelText,validLevel,type Level as LevelValue} from "../shared/level";
import {ticks} from "./plotZoom";
import type {Track} from "./Tracking";

type Sample=number|null;
type Lines={event?:number;matches:(string|null)[][];members:Sample[][];paths:string[];counts:number[];low:Sample[];high:Sample[]};
type Pair={profile?:boolean;a:Sample[];b:Sample[];matches:(string|null)[];event?:number;path:string;operation:string};
type Result={profile?:boolean;pair?:Pair;title:string; values:Sample[];lines?:Lines};
/** How a plot was made, so Figures can make it again (sending.ts). own: of the open run alone. */
export type Made={source:string;field:string;level:LevelValue;box?:Stream["box"];follow?:{radius:number;fixes:Record<string,{x:number;y:number}>};
  conditions:object[];statistic:string;threshold:number;what:"series"|"profile"|"distribution";own:boolean;storm?:string;t:{t:number;time:number}};
export type Chart=(Result|{title:string;data:Summary;kind?:string}) & {id:number;made?:Made};
const bands={none:"No shading",p10p90:"P10–P90",p25p75:"P25–P75",minmax:"Min–max"};

const quote=(s:string)=>'"'+s.replaceAll('"','""')+'"';

export function pairCsv(run:RunInfo,title:string,values:Sample[],pair:Pair) {
  const headers=["model_seconds","event_offset_seconds",quote("A · "+run.path),"B time",quote("B · "+pair.path),quote(pair.operation+" · "+title)];
  if(pair.profile) headers.unshift("level","model_height_km");
  const rows=values.map((v,i)=>{
    const t=pair.profile?Math.floor(i/run.nk):i,k=i%run.nk;
    return [...(pair.profile?[k,run.z![k]]:[]),run.times[t],pair.event===undefined?null:run.times[t]-run.times[pair.event],
      pair.a[i],quote(pair.matches[t]??""),pair.b[i],v].join(",");
  });
  return [headers.join(","),...rows,""].join("\r\n");
}

export function singleCsv(times:number[],title:string,values:Sample[]) {
  return ["model_seconds,"+quote(title),...values.map((v,i)=>[times[i],v].join(",")),""].join("\r\n");
}

export function distributionCsv(title:string,d:Summary) {
  return ["selection,metric,index,value",...Object.entries(d).flatMap(([key,value])=>
    (Array.isArray(value)?value:[value]).map((v,i)=>[quote(title),key,i,v].join(","))),""].join("\r\n");
}

export function seriesCsv(times:number[],title:string,values:Sample[],lines:Lines) {
  const headers=["model_seconds","event_offset_seconds","valid_count",quote("center · "+title),"low","high",
    ...lines.paths.flatMap(p=>[quote("matched time · "+p),quote("value · "+p)])];
  const rows=values.map((value,i)=>[times[i],lines.event===undefined?null:times[i]-times[lines.event],
    lines.counts[i],value,lines.low[i],lines.high[i],
    ...lines.members.flatMap((row,j)=>[quote(lines.matches[j][i]??""),row[i]])].join(","));
  return [headers.join(","),...rows,""].join("\r\n");
}

export function bandPath(low:Sample[],high:Sample[],x:(i:number)=>number,y:(v:number)=>number) {
  const parts:string[]=[];
  for(let i=0;i<low.length;i++) {
    if(low[i]===null || high[i]===null) continue;
    const start=i;
    parts.push("M"+x(i)+" "+y(low[i]!));
    while(i+1<low.length && low[i+1]!==null && high[i+1]!==null) {
      i++;
      parts.push("L"+x(i)+" "+y(low[i]!));
    }
    for(let j=i;j>=start;j--) parts.push("L"+x(j)+" "+y(high[j]!));
    parts.push("Z");
  }
  return parts.join(" ");
}
const ops={lt:"<",le:"≤",gt:">",ge:"≥"};
type Condition={field:string;level:LevelValue;op:keyof typeof ops;value:string};
const stats={min:"Minimum",max:"Maximum",mean:"Mean",below:"% of cells ≤",above:"% of cells ≥",percentile:"Percentile"};
type Stat=keyof typeof stats;

export function profileCsv(run:RunInfo,title:string,values:Sample[]) {
  return ["model_seconds,level,model_height_km,"+quote(title),...values.map((v,i)=>{
    const k=i%run.nk;
    return [run.times[Math.floor(i/run.nk)],k,run.z![k],v].join(",");
  }),""].join("\r\n");
}

export function downloadChart(run:RunInfo,result:Result|Chart) {
  const save=(name:string,csv:string)=>download(name+".csv",new Blob([csv],{type:"text/csv;charset=utf-8"}));
  if("data" in result) return save("distribution",distributionCsv(result.title,result.data));
  const {title,values,pair,lines}=result;
  if(pair) return save("paired-series",pairCsv(run,title,values,pair));
  if(result.profile) return save("profile",profileCsv(run,title,values));
  if(lines) return save("ensemble-series",seriesCsv(run.times,title,values,lines));
  save("series",singleCsv(run.times,title,values));
}

export function Curve({result,run,t,nested,go}:{go?:(t:number)=>void;nested?:boolean;result:Result;run:RunInfo;t:number}) {
  const {title,values,lines,pair}=result;
  const [showMembers,toggleMembers]=useState(true);
  const [over,setOver]=useState<number>();
  if(result.profile) return <div className="stack">{title} · {run.time_labels[t]}
    <TimeHeight run={run} t={t} a={values} go={go}/>
    <button onClick={()=>downloadChart(run,result)}>Download all levels</button>
  </div>;
  const csv=!nested && !pair && <button onClick={()=>downloadChart(run,result)}>Download CSV{lines && " · all members"}</button>;
  const change=pair && <>
    <div>B · {pair.path} · {pair.matches[t]??"no match"}</div>
    {pair.event!==undefined && <div>Event offset · {run.times[t]-run.times[pair.event]} s</div>}
    {pair.profile?<TimeHeight run={run} t={t} a={pair.a} b={pair.b} values={values} operation={pair.operation} go={go}/>:
      <Curve nested result={{title:pair.operation,values}} run={run} t={t} go={go}/>}
    <button onClick={()=>downloadChart(run,result)}>Download CSV · A, B and change</button>
  </>;
  if(pair?.profile) return <div className="stack">{title} · {run.time_labels[t]}{change}</div>;
  let lo=Infinity,hi=-Infinity;
  for(const row of pair?[pair.a,pair.b]:[values,...(lines?.members??[])]) for(const v of row) if(v!==null) {lo=Math.min(lo,v);hi=Math.max(hi,v);}
  if(!isFinite(lo)) return <div>{title} · No valid samples{csv}{change}</div>;
  const x=(i:number)=>56+228*(run.times[i]-run.times[0])/(run.times.at(-1)!-run.times[0]||1);
  const y=(v:number)=>lo===hi?53:94-82*(v-lo)/(hi-lo);
  const path=(samples:Sample[])=>samples.map((v,i)=>v===null?"":(samples[i-1]==null?"M":"L")+x(i)+" "+y(v)).join(" ");
  const last=run.times.length-1, at=over??t;
  // The output nearest the pointer: the axis is time, so uneven outputs are uneven here too.
  const nearest=(e:React.PointerEvent<SVGSVGElement>|React.MouseEvent<SVGSVGElement>)=>{
    const r=e.currentTarget.getBoundingClientRect(), px=300*(e.clientX-r.left)/r.width;
    return run.times.reduce((b,_,i)=>Math.abs(x(i)-px)<Math.abs(x(b)-px)?i:b,0);
  };
  const marks=[...new Set([0,1/3,2/3,1].map(f=>Math.round(f*last)))];
  return <div>{title}
    <svg viewBox="0 0 300 120" role="img" aria-label={title} style={{display:"block",width:"100%",fill:"currentColor",fontSize:9,cursor:go?"pointer":undefined}}
      onPointerMove={e=>setOver(nearest(e))} onPointerLeave={()=>setOver(undefined)} onClick={e=>go?.(nearest(e))}>
      <rect width="300" height="120" fill="transparent"/>
      {ticks(lo,hi).map(v=><g key={v}><text x="52" y={y(v)+3} textAnchor="end">{Number(v.toPrecision(4))}</text>
        <path d={"M56 "+y(v)+"H284"} stroke="currentColor" opacity=".15"/></g>)}
      {marks.map((i,j)=><g key={i}><text x={x(i)} y="112" textAnchor={!j?"start":i===last?"end":"middle"}>{run.time_labels[i]}</text>
        <path d={"M"+x(i)+" 98v3"} stroke="var(--dim)"/></g>)}
      <path d="M56 10V98H284" stroke="var(--dim)" fill="none"/>
      {lines && <path d={bandPath(lines.low,lines.high,x,y)} fill="var(--cyan)" opacity=".22"/>}
      {lines && showMembers && lines.members.map((row,j)=><g key={j} opacity=".55">
        <title>{lines.paths[j]}</title>
        <path d={path(row)} stroke="currentColor" fill="none"/>
        {row.map((v,i)=>v!==null && row[i-1]==null && row[i+1]==null &&
          <circle key={i} cx={x(i)} cy={y(v)} r="1.5"/>)}
      </g>)}
      {(pair?[pair.b,pair.a]:[values]).map((row,j)=><g key={j} color={pair&&!j?"currentColor":"var(--cyan)"}>
        <path d={path(row)} stroke="currentColor" fill="none" strokeWidth="2" strokeDasharray={pair&&!j?"5 3":undefined}/>
        {row.map((v,i)=>v!==null && row[i-1]==null && row[i+1]==null &&
          <circle key={i} cx={x(i)} cy={y(v)} r="2" fill="currentColor"/>)}
      </g>)}
      <line x1={x(t)} x2={x(t)} y1="8" y2="98" stroke="currentColor" strokeDasharray="3 3"/>
      {over!==undefined && <line x1={x(over)} x2={x(over)} y1="8" y2="98" stroke="var(--cyan)"/>}
    </svg>
    {run.time_labels[at]} · {pair?<>A solid {pair.a[at]?.toPrecision(5)??"—"} · B dashed {pair.b[at]?.toPrecision(5)??"—"}{change}</>:
      <>{values[at]?.toPrecision(5)??"—"} · {values.filter(v=>v!==null).length}/{run.times.length} valid</>}
    {lines?.event!==undefined && <div>Event offset · {run.times[t]-run.times[lines.event]} s</div>}
    {csv}
    {lines && <>
      <label><input type="checkbox" checked={showMembers} onChange={e=>toggleMembers(e.target.checked)}/> Show members</label>
      <details><summary>{lines.counts[t]}/{lines.paths.length} contributing · {run.time_labels[t]}</summary>
        {lines.paths.map((p,i)=><p key={p}>{p} · {lines.matches[i][t]??"no match"} · {lines.members[i][t]?.toPrecision(5)??"—"}</p>)}
      </details>
    </>}
  </div>;
}

type Box=RunInfo["extent"];
type SavedRegion={name:string;box:Box};

export function parseRegions(raw:string,extent:Box):SavedRegion[] {
  const list=JSON.parse(raw);
  const [left,right,bottom,top]=extent;
  if(!Array.isArray(list) || !list.every(r=>{
    const b=r?.box;
    return typeof r?.name==="string" && r.name.trim() && Array.isArray(b) && b.length===4 &&
      b.every(Number.isFinite) && left<=b[0] && b[0]<b[1] && b[1]<=right &&
      bottom<=b[2] && b[2]<b[3] && b[3]<=top;
  })) throw Error("Invalid stored regions");
  return list;
}

export function Regional({go,start,storm,radius,setRadius,plotsState,plotHost,firstPlot,run,t,box,picking,pick,clear,selectBox,filterMembers,ensemble,comparison}:{
  go?:(t:number)=>void; start:{field:string;level:LevelValue}; // (the selected map's fill, until a field or level is chosen here)
  storm?:{name:string;fixes:Track}; radius?:number; setRadius:(km?:number)=>void; // (radius: the region follows the storm)
  plotsState?:[Chart[],React.Dispatch<React.SetStateAction<Chart[]>>];
  plotHost?:HTMLElement|null; firstPlot?:()=>void; // (firstPlot: a plot is about to be drawn, with none there)
  comparison?:MapQuery["comparison"];
  ensemble?:Ensemble;
  filterMembers?:(subset:NonNullable<Ensemble["subset"]>)=>void;run:RunInfo;t:number;box:Stream["box"];
  picking:boolean;pick:()=>void;clear:()=>void;selectBox:(box:Box)=>void}) {
  const key="atmo3d.regions."+JSON.stringify([run.model,run.path,run.ni,run.nj,run.extent]);
  const [regions,setRegions]=useState(()=>{
    try {return parseRegions(localStorage.getItem(key)??"[]",run.extent);}
    catch {return null;}
  });
  const [draft,setDraft]=useState("");
  const name=draft.trim();
  const active=regions?.find(r=>r.box.every((v,i)=>v===box?.[i]));
  const duplicate=regions?.some(r=>r.name===name);
  useEffect(()=>setDraft(""),[box]);
  function store(next:SavedRegion[]) {
    setRetry(undefined);
    try {
      localStorage.setItem(key,JSON.stringify(next));
      setRegions(next);
      setDraft("");
      fail("");
    } catch {fail("Could not save regions in this browser.");}
  }
  const [chosen,choose]=useState<string>();
  const field=chosen ?? (run.fields.some(f=>f.name===start.field)?start.field:run.fill);
  const follow=storm && radius!==undefined && Object.keys(storm.fixes).length?{radius,fixes:Object.fromEntries(Object.entries(storm.fixes).map(([t,{x,y}])=>[t,{x,y}]))}:undefined;
  const [stat,setStat]=useState<Stat>("max");
  const [ownLevel,setLevel]=useState<LevelValue>();
  const level=ownLevel ?? start.level;
  const [threshold,setThreshold]=useState("-2");
  const [conditions,setConditions]=useState<Condition[]>([]);
  const [center,setCenter]=useState("mean");
  const [band,setBand]=useState<keyof typeof bands>("p10p90");
  const [memberOp,setMemberOp]=useState<Condition["op"]>("ge");
  const [memberCutoff,setMemberCutoff]=useState("");
  const [distribution,setDistribution]=useState(false);
  const localPlots=useState<Chart[]>([]);
  const [charts,setCharts]=plotsState??localPlots;
  const next=useRef(charts.reduce((n,c)=>Math.max(n,c.id+1),0));
  function update(i:number,patch:Partial<Condition>) {
    setConditions(conditions.map((c,j)=>i===j?{...c,...patch}:c));
  }
  const [completed,setCompleted]=useState<number>();
  const [progress,status]=useState("");
  const [error,fail]=useState("");
  const [retry,setRetry]=useState<()=>void>();
  const controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  const current=run.fields.find(f=>f.name===field)!;
  const thresholded=stat==="below"||stat==="above", percentile=stat==="percentile";
  const at=(k:LevelValue)=>typeof k==="number"?"level "+k:levelText(k,run.z);
  async function compute(name:string,statistic:Stat,k:LevelValue,cutoff:number,action?:string) {
    fail("");setRetry(undefined);
    if(conditions.some(c=>!c.value.trim() || !Number.isFinite(Number(c.value)) ||
        !validLevel(c.level,run.nk))) {
      fail("Check the filter levels and thresholds.");return;
    }
    const filters=conditions.map(c=>{
      const f=run.fields.find(item=>item.name===c.field)!;
      return c.field+(f.ndim===3?(typeof c.level==="number"?" L"+c.level:" at "+at(c.level)):"")+" "+ops[c.op]+" "+c.value+" "+f.units;
    });
    const query={source:run.source,field:name,level:k,box:follow?undefined:box,follow,
      conditions:conditions.map(c=>({...c,value:Number(c.value)}))};
    const id=next.current++;
    const made:Made={...query,statistic,threshold:cutoff,storm:follow&&storm!.name,t:{t,time:run.times[t]},
      what:distribution?"distribution":action==="profile"||action==="paired-profile"?"profile":"series",
      own:action!=="paired-profile"&&action!=="paired-series"&&action!=="ensemble-series"};
    const f=run.fields.find(item=>item.name===name)!;
    const percent=statistic==="below"||statistic==="above";
    const single=action==="profile", profile=single||action==="paired-profile";
    const title=(distribution?run.time_labels[t]:statistic==="percentile"?"Percentile "+cutoff:percent?stats[statistic]+" "+cutoff:stats[statistic])+" · "+name+" ("+f.units+")"+
      (profile?" · all model levels":f.ndim===3?" · "+at(k):"")+(follow?" · within "+follow.radius+" km of "+storm!.name:active?" · "+active.name:"")+(follow?"":box?" · "+box.map(n=>n.toFixed(2)).join(", ")+" km":" · domain")+
      (filters.length?" · where "+filters.join(" and "):"");
    if(action==="apply-subset" && filterMembers) {
      const value=Number(memberCutoff);
      if(!memberCutoff.trim() || !Number.isFinite(value)) return fail("Enter a finite member cutoff.");
      filterMembers({title:title+" "+ops[memberOp]+" "+value+" "+(percent?"%":f.units),
        rule:JSON.stringify({...query,statistic,threshold:cutoff,op:memberOp,cutoff:value})});
      return;
    }
    controller.current?.abort();
    const ctrl=new AbortController();
    controller.current=ctrl;
    const values:Sample[]=[];
    try {
      if(distribution) {
        setCompleted(undefined);status("Computing distribution");
        const response=await fetch("api/distribution",{method:"POST",signal:ctrl.signal,
          headers:{"Content-Type":"application/json"},body:JSON.stringify({...query,t})});
        const data=await response.json();
        if(!response.ok) throw Error(typeof data.detail==="string"?data.detail:"Check distribution inputs");
        if(ctrl.signal.aborted) return;
        if(!charts.length) firstPlot?.();
        setCharts(old=>[{title,data,id,made},...old]);
        return;
      }
      const ref=action==="paired-profile"||action==="paired-series"?comparison:undefined;
      const pair:Pair|undefined=ref?{profile,path:ref.run.path,event:ref.events?.[0],matches:[],a:[],b:[],
        operation:ref.percent?"100 × (A − B) / B (%)":percent?"A − B (percentage points)":"A − B ("+f.units+")"}:undefined;
      const group=action==="ensemble-series"?ensemble:undefined;
      const paths=group?[run.path,...group.folders]:[];
      const lines:Lines|undefined=group?{paths,event:group.events?.[0],matches:paths.map(()=>[]),members:paths.map(()=>[]),counts:[],low:[],high:[]}:undefined;
      const minimum=group?.minimumPercent===undefined?group?.minimum:Math.ceil(paths.length*group.minimumPercent/100);
      const extra=single?{time_height:true}:ref?{time_height:profile,reference_id:ref.run.source,reference_t:ref.t,events:ref.events,percent:ref.percent}:group?{ensemble_id:group.id,events:group.events,center,band,minimum,
        subset:group.subset?JSON.parse(group.subset.rule):undefined}:undefined;
      let start=0;
      while(start<run.times.length) {
        setCompleted(start);status("Computing "+start+" / "+run.times.length);
        const response=await fetch(ref?"api/reference/series":group?"api/ensemble/series":"api/series",{method:"POST",signal:ctrl.signal,
          headers:{"Content-Type":"application/json"},body:JSON.stringify({...query,...extra,start,statistic,threshold:cutoff})});
        const data=await response.json();
        if(!response.ok) throw Error(typeof data.detail==="string"?data.detail:"Check series inputs");
        if(ctrl.signal.aborted) return;
        const batch=lines||pair?data.values:data;
        if(!batch.length) throw Error("No outputs returned");
        start+=batch.length;
        if(single && !Array.isArray(batch[0])) throw Error("Single-run profiles require the updated Explore service.");
        if(profile && [batch,...(data.members??[])].some(rows=>rows.some((row:Sample[])=>!Array.isArray(row)||row.length!==run.nk)))
          throw Error("Incomplete time–height response");
        values.push(...(profile?batch.flat():batch));
        if(pair) {
          pair.a.push(...(profile?data.members[0].flat():data.members[0]));
          pair.b.push(...(profile?data.members[1].flat():data.members[1]));
          pair.matches.push(...data.matches[1]);
        }
        if(lines) {
          lines.members.forEach((row,i)=>row.push(...data.members[i]));
          lines.matches.forEach((row,i)=>row.push(...data.matches[i]));
          lines.counts.push(...data.counts);
          lines.low.push(...(data.low??[])); lines.high.push(...(data.high??[]));
        }
      }
      const label=ref?title+(ref.events?" · event-relative":ref.t!==undefined?" · fixed B":" · model time"):group?title+(group.events?" · event-relative":"")+" · "+center+" · "+bands[band]+" · minimum "+minimum+
        (group.subset?" · filter "+group.subset.title:""):title;
      if(!charts.length) firstPlot?.();
      setCharts(old=>[{title:label,profile:single,values,lines,pair,id,made},...old]);
    } catch(e) {
      if(!ctrl.signal.aborted) {
        fail(String(e));
        setRetry(()=>()=>compute(name,statistic,k,cutoff,action));
      }
    } finally {if(controller.current===ctrl) status("");}
  }
  const plots=<div className="stack regional-plots" style={{minWidth:0,overflowWrap:"anywhere"}}>
    {charts.map(result=><section key={result.id} className="stack" aria-label={result.title}>
      {"data" in result?<><strong>{result.title}</strong><Distribution data={result.data} selected={result.kind}
          change={kind=>setCharts(old=>old.map(c=>c===result?{...result,kind}:c))}/>
        <button onClick={()=>downloadChart(run,result)}>Download distribution CSV</button></>:
        <Curve result={result} run={run} t={t} go={go}/>}
      <button onClick={()=>setCharts(old=>old.filter(c=>c!==result))}>Remove plot</button>
    </section>)}
  </div>;
  return <details className="regional" onToggle={e=>{if(!e.currentTarget.open) clear();}}>
    <summary>Time series &amp; distributions</summary>
    <div className="stack">
      {progress&&<Activity label={"Regional · "+progress} done={completed} total={run.times.length} cancel={()=>controller.current?.abort()}/>}
      <strong>{follow?"Around "+storm!.name:box?"Selected region":"Full domain"}</strong>
      {storm && <label><input type="checkbox" checked={!!follow} disabled={!!progress || !Object.keys(storm.fixes).length}
        onChange={e=>setRadius(e.target.checked?10:undefined)}/> Follow {storm.name}{!Object.keys(storm.fixes).length && " (track it first)"}</label>}
      {follow && <><label>Radius (km)<input type="number" min="0.1" step="any" required key={radius} defaultValue={radius}
          onBlur={e=>{const km=e.currentTarget.valueAsNumber;if(km>0) setRadius(km); else e.currentTarget.value=String(radius);}}/></label>
        <small>Centered on the fix at each output, or between the fixes on either side. Outputs outside the track are gaps.</small></>}
      {box&&!follow&&<small>x {box[0].toFixed(2)} – {box[1].toFixed(2)} km · y {box[2].toFixed(2)} – {box[3].toFixed(2)} km</small>}
      <button className="primary-action" onClick={pick}>{picking?"Cancel drawing":box?"Redraw region":"Draw region"}</button>
      {picking && <span>Drag a rectangle on the map.</span>}
      {!picking && regions===null && <span>Saved regions unavailable in this browser.</span>}
      {!picking && regions && regions.length>0 && <label>Region
        <select value={active?.name??""} onChange={e=>{
          const region=regions.find(r=>r.name===e.target.value);
          if(region) selectBox(region.box);
          else clear();
        }}>
          <option value="">{box&&!active?"Drawn rectangle":"Full domain"}</option>
          {regions.map(r=><option key={r.name}>{r.name}</option>)}
        </select>
      </label>}
      {!picking && box && regions && (active?
        <button onClick={()=>store(regions.filter(r=>r!==active))}>Forget saved region</button>:
        <form className="stack" onSubmit={e=>{
          e.preventDefault();
          if(name&&!duplicate) store([...regions,{name,box}]);
        }}>
          <input aria-label="Region name" placeholder="Region name (optional)" maxLength={64}
            value={draft} onChange={e=>setDraft(e.target.value)}/>
          {duplicate && <span>That name is already in use.</span>}
          <button disabled={!name||duplicate}>Save region</button>
        </form>)}
      {box && !active && <button onClick={clear}>Use full domain</button>}
      {progress && <button onClick={()=>controller.current?.abort()}>Stop · {progress}</button>}
      {error && <span role="alert">{error} {retry && <button onClick={retry}>Retry previous request</button>}</span>}
      {!progress && !picking && <>
        <label>Analysis<select value={distribution?"dist":"series"} onChange={e=>setDistribution(e.target.value==="dist")}>
          <option value="series">Time series</option><option value="dist">Distribution · {run.time_labels[t]}</option>
        </select></label>
        {conditions.map((c,i)=>{
          const f=run.fields.find(item=>item.name===c.field)!;
          return <div key={i} className="stack">
            <strong>{i?"And":"Where"}</strong>
            <FieldPicker fields={run.fields} title={"Condition "+(i+1)} value={c.field}
              choose={field=>update(i,{field,level:0})}/>
            {f.ndim===3 && <Level run={run} k={c.level} name={"Condition "+(i+1)} set={level=>update(i,{level})}/>}
            <label>Comparison<select value={c.op} onChange={e=>update(i,{op:e.target.value as Condition["op"]})}>
              {Object.entries(ops).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>
            <label>Cutoff ({f.units})<input type="number" step="any" value={c.value}
              onChange={e=>update(i,{value:e.target.value})}/></label>
            <button onClick={()=>setConditions(conditions.filter((_,j)=>i!==j))}>Remove condition</button>
          </div>;
        })}
        <button disabled={conditions.length>=8} onClick={()=>setConditions([...conditions,
          {field,level:current.ndim===3?level:0,op:"gt",value:""}])}>Add condition</button>
        {!distribution && run.fields.some(f=>f.name==="zvort") && <button onClick={()=>compute("zvort","max",0,0)}>Maximum surface vorticity</button>}
        {!distribution && run.fields.some(f=>f.name==="thpert") && <>
          <button onClick={()=>compute("thpert","min",0,0)}>Minimum surface θ′</button>
          <button onClick={()=>{choose("thpert");setLevel(0);setStat("below");setThreshold("-2");}}>Set cold pool · θ′ ≤ −2 K</button>
        </>}
        <FieldPicker fields={run.fields} value={field} title="Analyze" choose={choose}/>
        <form onSubmit={e=>{e.preventDefault();void compute(field,stat,current.ndim===3?level:0,thresholded||percentile?Number(threshold):0,
            (e.nativeEvent as SubmitEvent).submitter?.id);}}>
          {current.ndim===3 && <Level run={run} k={level} name="Analyze" set={setLevel}/>}
          {!distribution && <><label>Statistic<select value={stat} onChange={e=>{
            const next=e.target.value as Stat;
            if((next==="percentile")!==percentile) setThreshold(next==="percentile"?"90":"-2");
            setStat(next);
          }}>
            {Object.entries(stats).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
          {thresholded && <label>Threshold ({current.units})<input type="number" required step="any"
            value={threshold} onChange={e=>setThreshold(e.target.value)}/>Percent of valid cells, unweighted</label>}
          {percentile && <label>Percentile (0–100)<input type="number" required min="0" max="100" step="any"
            value={threshold} onChange={e=>setThreshold(e.target.value)}/></label>}
          </>}
          <button>{distribution?"Compute distribution":"Compute time series"}</button>
          {!distribution && current.ndim===3 && run.z && <button id="profile">Vertical profile and time–height · all outputs</button>}
          {comparison && !distribution && <>
            <small>Compute A and B on their native grids using map time settings. Storm translations affect the map only.</small>
            {current.ndim===3 && run.z && <button id="paired-profile" disabled={!!follow}>Compare time–height · all levels</button>}
            <button id="paired-series" disabled={!!follow}>Compare time series · {comparison.percent?"% change":"A − B"}</button>
          </>}
          {ensemble && !distribution && <>
            <label>Ensemble center<select value={center} onChange={e=>setCenter(e.target.value)}>
              <option value="mean">Mean</option><option value="median">Median</option>
            </select></label>
            <label>Shading<select value={band} onChange={e=>setBand(e.target.value as keyof typeof bands)}>
              {Object.entries(bands).map(([key,label])=><option key={key} value={key}>{label}</option>)}
            </select></label>
            <small>Native grids · {ensemble?.events?"event-relative":"model"} time ±1 s. Member filters apply at each output.
              Minimum coverage masks the center and shading.</small>
            <button id="ensemble-series" disabled={!!follow}>Compute ensemble time series</button>
          </>}
          {filterMembers && !distribution && <>
            <label>Keep members where this statistic is
              <select value={memberOp} onChange={e=>setMemberOp(e.target.value as Condition["op"])}>
                {Object.entries(ops).map(([k,v])=><option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label>Member cutoff ({thresholded?"%":current.units})
              <input type="number" step="any" value={memberCutoff} onChange={e=>setMemberCutoff(e.target.value)}/>
            </label>
            <button id="apply-subset" disabled={!!follow}>Apply ensemble filter</button>
          </>}
        </form>
      </>}
      {plotHost?createPortal(plots,plotHost):plots}
    </div>
  </details>;
}
