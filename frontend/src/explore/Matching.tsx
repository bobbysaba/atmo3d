// The Layers section's ensemble and comparison cards (moved out of App unchanged).
import type { ReactNode } from "react";
import type { Ensemble, Layer, MapQuery, RunInfo } from "../shared/api";
import { Composite } from "./Tracking";

export function EventTimes({paths,labels,events,apply,tolerance=1}:{tolerance?:number;paths:string[];labels:string[][];events?:number[];
  apply:(events?:number[])=>void}) {
  return <details>
    <summary>{events?"Event-relative time (±"+tolerance+" s)":"Match relative to events"}</summary>
    <form className="stack" onSubmit={e=>{
      e.preventDefault();
      const form=new FormData(e.currentTarget);
      apply(form.getAll("event").map(Number));
    }}>
      <small>Choose the output marking the same event in each run. Matches use seconds before or after that event.</small>
      {paths.map((path,j)=><label key={j} title={path}>
        {j===0?"A":paths.length===2?"B":"Run "+(j+1)} · {path}
        <select name="event" required defaultValue={events?.[j]??""}>
          <option value="" disabled>Choose event output</option>
          {labels[j].map((label,i)=><option key={i} value={i}>{label}</option>)}
        </select>
      </label>)}
      <button>Apply event times</button>
      {events && <button type="button" onClick={()=>apply()}>Return to model time</button>}
    </form>
  </details>;
}

export function EnsembleCard({run,ens,units,region,decisions,update,align,exporting,canExport,exportGrid,end}:{
  run:RunInfo; ens:Ensemble; units?:string; region?:RunInfo["extent"]; decisions?:Layer["decisions"];
  update:(change:Partial<Ensemble>)=>void; align:(alignment?:string,trackSummary?:string[])=>void;
  exporting:boolean; canExport:boolean; exportGrid:()=>void; end:()=>void;
}) {
  return <>
    <strong>Ensemble · primary fill</strong>
    <small className="match-note" role="note">
      <b>Members</b> {ens.folders.length+1}{ens.subset?" before the member filter":""}
      {" · "}<b>Time</b> {ens.events?"event-relative (±1 s)":"model time (±1 s)"}
      {" · "}<b>Space</b> {ens.alignment?"storm-centred composite":"native grid"}
      {" · "}<b>Coverage</b> {ens.stat==="count"?"valid members per cell":ens.minimumPercent!==undefined?"≥ "+ens.minimumPercent+"% of runs":"≥ "+ens.minimum+" valid"}
      {decisions && " · "+decisions.filter(d=>d.status==="included").length+" included now"}
    </small>
    <details><summary>{ens.folders.length+1} runs · matching model grids</summary>
      {[run.path,...ens.folders].map(path=><p key={path}>{path}</p>)}</details>
    <small>{ens.events?"Event-relative":"Model"} time ±1 s. Other layers use the current run.</small>
    {ens.labels && <EventTimes key={ens.id} paths={[run.path,...ens.folders]} labels={[run.time_labels,...ens.labels]}
      events={ens.events} apply={events=>update({events})}/>}
    {run.uniform_grid && <Composite key={ens.id} run={run} group={ens.id} aligned={ens.alignment}
      apply={align}/>}
    {ens.trackSummary && <details><summary>Member tracking results</summary>
      {[run.path,...ens.folders].map((path,i)=><p key={path}>{path} · {ens.trackSummary![i]}</p>)}
    </details>}
    {run.track_metrics && <small>Use Storm tracking below to initialize all members from one fix.</small>}
    {ens.alignment && <small>Only the fill is translated. Contours, winds and diagnostic filters stay on native grids.
      Probability regions use the centered grid. Hover for valid counts.</small>}
      {decisions && <details><summary>{decisions.filter(d=>d.status==="included").length} of {decisions.length} selected</summary>
        {decisions.map((d,i)=><p key={i}>{i===0?run.path:ens.folders[i-1]} · {d.status}{d.time && " · "+d.time}
          {d.value!==undefined && " · "+d.value}</p>)}
      </details>}
    {ens.subset ? <>
      <strong>Member filter · evaluated at each output</strong>
      <small>{ens.subset.title}</small>
      <button onClick={()=>update({subset:undefined})}>Clear member filter</button>
    </> : <small>Use Time series &amp; distributions → Apply ensemble filter to select members by diagnostic.</small>}
    <select aria-label="Ensemble statistic" value={ens.stat} onChange={e=>update({stat:e.target.value})}>
      {Object.entries({mean:"Mean",median:"Median",sd:"Population standard deviation",min:"Minimum",
        max:"Maximum",percentile:"Percentile",iqr:"Interquartile range",count:"Valid count",prob:"Threshold probability"})
        .map(([key,label])=><option key={key} value={key}>{label}</option>)}
    </select>
    {ens.stat==="prob" && <>
      <select aria-label="Threshold direction" value={ens.above?"above":"below"}
        onChange={e=>update({above:e.target.value==="above"})}>
        <option value="above">Strictly above</option><option value="below">Strictly below</option>
      </select>
      <label>Threshold ({units})
        <input type="number" step="any" defaultValue={ens.threshold} onBlur={e=>{
          if (Number.isFinite(e.target.valueAsNumber)) update({threshold:e.target.valueAsNumber});
          else e.target.value=String(ens.threshold);
        }} onKeyDown={e=>{if(e.key==="Enter") e.currentTarget.blur();}}/></label>
      <select aria-label="Probability area" value={ens.spatial??"cell"}
        onChange={e=>update({spatial:e.target.value as typeof ens.spatial})}>
        <option value="cell">At each cell</option>
        <option value="circle" disabled={!run.uniform_grid}>Within a radius</option>
        <option value="region">Anywhere in analysis region</option>
      </select>
      {ens.spatial==="circle" && <label>Radius (km)
        <input type="number" min={0} step="any" value={ens.radius??1}
          onChange={e=>update({radius:Number(e.target.value)})}/></label>}
      {ens.spatial==="region" && <small>{region?"Drawn analysis rectangle":"Full domain"} · Draw or select a region
        in Time series &amp; distributions. Closing that tool resets to the full domain.</small>}
      <label>Past minutes (0 = current output)
        <input type="number" min={0} step="any" value={ens.minutes??0}
          onChange={e=>update({minutes:Number(e.target.value)})}/></label>
      <small>Each time-matched member votes once. Any crossing counts. Members with no finite
        sample in the window are excluded. Hover for the valid count.</small>
    </>}
    {ens.stat==="percentile" && <label>Percentile <input type="number" min={0} max={100} step="any"
      value={ens.percentile} onChange={e=>update({percentile:Number(e.target.value)})}/></label>}
    {ens.stat!=="count" && <>
      <label>Minimum coverage<select value={ens.minimumPercent===undefined?"count":"percent"}
        onChange={e=>update({minimum:1,minimumPercent:e.target.value==="percent"?50:undefined})}>
        <option value="count">Member count</option><option value="percent">% of all runs</option>
      </select></label>
      {ens.minimumPercent!==undefined ? <label>Minimum (%) <input type="number" min={1} max={100}
        value={ens.minimumPercent} onChange={e=>update({minimumPercent:Number(e.target.value)})}/></label>
        : <label>Minimum valid members <input type="number" min={1} max={ens.folders.length+1}
      value={ens.minimum} onChange={e=>update({minimum:Number(e.target.value)})}/></label>}
    </>}
    <button disabled={exporting || !canExport} onClick={exportGrid}>
      {exporting?"Preparing NetCDF…":"Download full grid · NetCDF"}</button>
    <small>Current output only. Includes member paths and coverage.</small>
    <button onClick={end}>End ensemble</button>
  </>;
}

type Comparison = NonNullable<MapQuery["comparison"]>;
/** q and setQ are the Explore query; changeScale is the A − B colorbar controls. */
export function ComparisonCard({run,q,setQ,changeScale,stopPan}:{run:RunInfo;q:MapQuery&{comparison:Comparison};
  setQ:(q:MapQuery|((p:MapQuery)=>MapQuery))=>void; changeScale:ReactNode; stopPan:()=>void}) {
  const comparison=q.comparison, triptych=!!comparison.triptych;
  return <>
    <strong>Comparison · {!run.z?"radar sweeps":comparison.run.interpolated?"different grids":"matching model grids"}</strong>
    <small className="match-note" role="note">
      <b>Time</b> {comparison.events?"event-relative: seconds from each run's chosen event (±1 s)":
        comparison.t!==undefined?"B fixed at "+comparison.run.time_labels[comparison.t]:run.z?"same model time (±1 s)":"same time since the first volume (±1 s)"}
      {" · "}<b>Space</b> {!run.z?"same radar; sweeps matched by elevation, no displacement correction":comparison.alignment?"storm-centred composite (fill only)":comparison.run.interpolated?"B interpolated to A's grid (blank outside B); storm alignment and paired plots need matching grids":"native grid coordinates, no displacement correction"}
      {" · "}<b>Value</b> {comparison.percent?"100 × (A − B) / B, cells with B = 0 masked":"A − B"}
    </small>
    {q.mode==="map" && !q.scene?<label><input type="checkbox" checked={triptych}
      onChange={e=>{stopPan();setQ({...q,view:undefined,comparison:{...comparison,triptych:e.target.checked}});}}/>
      Show A, B and change together</label>:<small>Choose A | B | change in Layout for three maps.</small>}
    {triptych && <div>Change scale {changeScale}</div>}
    <small title={comparison.run.path}>B = {comparison.run.name} · Other layers and diagnostics use A.</small>
    <select aria-label="Comparison operation" value={comparison.percent?"percent":"signed"}
      onChange={e=>setQ({...q,bounds:undefined,comparison:{...comparison,percent:e.target.value==="percent"}})}>
      <option value="signed">A − B</option>
      <option value="percent">100 × (A − B) / B · zero B masked</option>
    </select>
    {run.uniform_grid && comparison.run.uniform_grid && !comparison.run.interpolated && <Composite paired key={comparison.run.source}
      run={run} group={comparison.run.source} aligned={comparison.alignment}
      apply={alignment=>setQ(prev=>prev.comparison?.run===comparison.run?
        {...prev,bounds:undefined,comparison:{...prev.comparison,alignment}}:prev)}/>}
    <EventTimes key={comparison.run.source} paths={[run.path,comparison.run.path]}
      labels={[run.time_labels,comparison.run.time_labels]} events={comparison.events}
      apply={events=>setQ({...q,comparison:{...comparison,events,t:undefined}})}/>
    {!comparison.events && <select aria-label="Reference output" value={comparison.t??""}
      onChange={e=>setQ({...q,comparison:{...comparison,t:e.target.value===""?undefined:Number(e.target.value)}})}>
      <option value="">{run.z?"Match model time (±1 s)":"Match time since the first volume (±1 s)"}</option>
      {comparison.run.time_labels.map((label,i)=><option key={i} value={i}>Fixed · {label}</option>)}
    </select>}
    <button onClick={()=>setQ({...q,comparison:undefined,bounds:undefined,cmap:undefined,log:undefined})}>End comparison</button>
  </>;
}
