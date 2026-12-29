import {timeLink} from "./workspace";
// Cards of the inspector's Layers section: contours, layer groups and a linked map's links
// (moved out of App unchanged; App keeps the query and passes what each card edits).
import { EventTimes } from "./Matching";
import { useState, type ReactNode } from "react";
import { filterPaths, panelTimesUrl, useRead, type Catalog } from "./Datasets";
import { MAX_CONTOURS, type Contour, type MapQuery, type Panel, type RunInfo } from "../shared/api";
import { ContourLook, nextContour } from "./ContourLook";
import { FieldPicker } from "../shared/FieldPicker";
import { Level } from "../shared/Level";
import type { Level as LevelValue } from "../shared/level";
import { applyGroup, groupOf, type LayerGroup } from "./layerGroups";

/** The selected map's contour cards and + Contour. map: the selected map's query, for the
 * first contour's defaults; set replaces the whole list. */
export function ContourCards({run,fields,lines,map,set,levelLabel,cardKey,also}:{
  run:RunInfo; fields:RunInfo["fields"]; lines:Contour[]; map:MapQuery; set:(list:Contour[])=>void;
  levelLabel:(k:LevelValue)=>string; cardKey:string;
  also?:(contour:Contour,others:Contour[])=>ReactNode; // (the card's "Also show on…")
}) {
  if(!fields.length) return null;
  const change=(i:number,part:Partial<Contour>)=>set(lines.map((x,j)=>j===i?{...x,...part}:x));
  return <>
    {(lines.length ? lines : [undefined]).map((c,i)=>
      <details className="layer-card" open key={i}>
      <summary>Contour{lines.length>1?" "+(i+1):""} · {c?.field??"Off"} {c&&levelLabel(c.k)}</summary>
      <div className="layer">
      <FieldPicker fields={fields} title={"Contour"+(i?" "+(i+1):"")} value={c?.field??""} off
        choose={field=>set(!field?lines.filter((_,j)=>j!==i):c?lines.map((x,j)=>j===i?{...x,field}:x):
          [{field,k:map.ck,levels:map.levels,style:map.contourStyle}])}/>
      {c && <><Level run={run} k={c.k} name={"contour"+(i?" "+(i+1):"")} set={k=>change(i,{k})}/>
      <ContourLook key={cardKey+":"+i} levels={c.levels} setLevels={levels=>change(i,{levels})}
        style={c.style} setStyle={style=>change(i,{style})}/>
      <div className="contour-actions">
        <button disabled={lines.length>=MAX_CONTOURS} title="Add a copy below, in the next unused colour"
          onClick={()=>set([...lines.slice(0,i+1),{...c,style:nextContour(lines)},...lines.slice(i+1)])}>Duplicate</button>
        <button onClick={()=>set(lines.filter((_,j)=>j!==i))}>Remove</button>
      </div>
      {also?.(c,lines.filter((_,j)=>j!==i))}</>}
    </div></details>)}
    {lines.length > 0 && <button className="add-contour" disabled={lines.length>=MAX_CONTOURS}
      title={lines.length>=MAX_CONTOURS?"Up to "+MAX_CONTOURS+" contours":"Add a contour in the next unused colour"}
      onClick={()=>{
        const last=lines[lines.length-1];
        const field=fields.find(f=>!lines.some(x=>x.field===f.name))?.name??last.field;
        set([...lines,{field,k:last.k,levels:field===last.field?last.levels:"auto",style:nextContour(lines)}]);
      }}>+ Contour</button>}
  </>;
}

/** Saved layer groups (kept in this browser), applied to the selected map. */
export function LayerGroupsCard({groups,keep,run,map,matching,apply,notice}:{
  groups:LayerGroup[]; keep:(next:LayerGroup[])=>void; run:RunInfo; map:MapQuery;
  matching:boolean; apply:(next:MapQuery)=>void; notice:(text:string)=>void; // matching: a comparison or ensemble is open
}) {
  return <details className="layer-card"><summary>Layer groups · {groups.length}</summary><div className="layer stack">
    <small>The selected map’s fill, overlays, contour and vectors, reapplied by height. Kept in this browser.</small>
    {groups.map((g,i)=><div key={g.name+i}>
      <button disabled={matching} title={"Fill "+g.fill+(g.contour?" · contour "+g.contour:"")+(g.overlays?.length?" · "+g.overlays.length+" overlays":"")}
        onClick={()=>{
          const next=applyGroup(g,map,run);
          if(Array.isArray(next)) {notice(g.name+" needs "+next.join(", ")+", missing from this dataset.");return;}
          apply(next);
        }}>{g.name}</button>
      <button aria-label={"Delete layer group "+g.name} onClick={()=>keep(groups.filter((_,j)=>j!==i))}>×</button>
    </div>)}
    <form onSubmit={e=>{
      e.preventDefault();
      const name=String(new FormData(e.currentTarget).get("name")).trim();
      if(!name) return;
      keep([...groups.filter(g=>g.name!==name),groupOf(name,map,run)]);
      e.currentTarget.reset();
    }}><input name="name" aria-label="Layer group name" placeholder="Group name" maxLength={60} required/>
      <button disabled={!!map.analysis || matching}>Save current layers</button></form>
  </div></details>;
}

/** How linked map `index` (1-3) follows map 1: storm, time, extent and cursor. */
export function MapLinks({index,item,run,storms,displayed,triptych,ownView,change,summary}:{
  index:number; item:Panel; run:RunInfo; storms:number; displayed?:number; triptych:boolean;
  ownView:()=>Panel["view"]; change:(item:Panel)=>void; summary:string;
}) {
  const title="Map "+(index+1), nt=run.times.length;
  const [browse,setBrowse]=useState(false);
  const catalog=useRead<Catalog>(browse?"api/datasets":undefined);
  const [filter,setFilter]=useState("");
  const choices=filterPaths(catalog.data?.paths??[],[],filter,false,catalog.data?.metadata);
  const outputs=useRead<Pick<RunInfo,"times"|"time_labels">>(browse && item.folder && catalog.data?.paths.includes(item.folder)
    ?panelTimesUrl(run.source,item.folder):undefined);
  const other=outputs.data;
  const events=item.panelEvents && other && [run.times.indexOf(item.panelEvents[0]),other.times.indexOf(item.panelEvents[1])];
  return <div className="layer">{title}
    {run.z && !triptych && <details className="layer-card" onToggle={e=>setBrowse(e.currentTarget.open)}>
      <summary>Dataset · {item.folder??"Open run"}</summary>
      {browse && !catalog.data && !catalog.error && <small role="status">Scanning configured folders…</small>}
      <label>Filter runs<input type="search" value={filter} onChange={e=>setFilter(e.target.value)}/></label>
      <label>Dataset<select aria-label={title+" dataset"} value={item.folder??""} style={{maxWidth:"100%"}}
        onChange={e=>change({...item,folder:e.target.value||undefined,panelEvents:undefined,panelTolerance:undefined})}>
        <option value="">Open run · {run.name}</option>
        {item.folder && !choices.includes(item.folder) && <option value={item.folder}>{item.folder}</option>}
        {choices.filter(path=>path!==run.path).map(path=><option key={path} value={path}>{path}</option>)}
      </select></label>
      {catalog.error && <small role="alert">{catalog.error}</small>}
      <button onClick={catalog.retry}>Rescan datasets</button>
      {item.folder && <>
        <label>Nearest output within (s)
          <input type="number" aria-label={title+" matching tolerance in seconds"} min={0} step="any" required
            key={item.folder+":"+item.panelTolerance} defaultValue={item.panelTolerance??1} onBlur={e=>{
              const input=e.currentTarget;
              if(!input.validity.valid) {input.value=String(item.panelTolerance??1);return;}
              if(input.valueAsNumber!==(item.panelTolerance??1)) change({...item,panelTolerance:input.valueAsNumber});
            }}/>
        </label>
        <small>Use 0 for exact matches. A missing match leaves a gap. A wider tolerance can repeat an output.</small>
        {events?.includes(-1) && <small role="alert">A saved event output is missing. Choose new events or return to model time.</small>}
        {outputs.error && <small role="alert">{outputs.error}</small>}
        {other && <EventTimes key={JSON.stringify([item.folder,item.panelEvents])} paths={[run.path,item.folder]}
          labels={[run.time_labels,other.time_labels]} events={events} tolerance={item.panelTolerance??1}
          apply={indices=>change({...item,panelEvents:indices?[run.times[indices[0]],other.times[indices[1]]]:undefined})}/>}
        <small>Time offsets, storm tracks, 3D and diagnostics use the open run. Choose Open run to make this map the leader.</small>
      </>}
    </details>}
    {run.track_metrics && <>
      <select aria-label={title+" storm"} value={item.storm??""} onChange={e=>change(
        {...item,storm:e.target.value===""?undefined:Number(e.target.value)})}>
        <option value="">Active storm</option>
        {Array.from({length:storms},(_,j)=><option key={j} value={j}>Storm {j+1}</option>)}
      </select>
      <label><input type="checkbox" checked={!!item.offset} onChange={e=>change(
        {...item,offset:e.target.checked?[0,0]:undefined})}/> Follow while zoomed</label>
      {item.offset && ["x","y"].map((axis,j)=><label key={axis}>Center offset {axis} (km)
        <input type="number" step="any" key={item.offset![j]} defaultValue={item.offset![j]} required onBlur={e=>{
          if(!e.target.validity.valid) {e.target.value=String(item.offset![j]);return;}
          const offset:[number,number]=[...item.offset!];
          offset[j]=Number(e.target.value);
          change({...item,offset});
        }}/></label>)}
    </>}
    <label>Time<select aria-label={title+" time link"} value={item.timeGroup??(item.hold!==undefined?"hold":item.dt!==undefined?"offset":"")}
      onChange={e=>change(timeLink(item,e.target.value,displayed))}>
      <option value="">Linked to map 1</option><option value="offset">Offset by outputs</option>
      <option disabled={displayed===undefined} value="B">Group B · shared output</option>
      <option disabled={displayed===undefined} value="hold">Freeze displayed output</option></select></label>
    {item.dt!==undefined && <label>Outputs<input type="number" step={1} min={1-nt} max={nt-1} value={item.dt}
      aria-label={title+" output offset"} onChange={e=>Number.isInteger(e.target.valueAsNumber) &&
        change({...item,dt:e.target.valueAsNumber})}/></label>}
    {item.hold!==undefined && <><select aria-label={title+(item.timeGroup?" group B output":" frozen output")} value={item.hold}
      onChange={e=>change({...item,hold:Number(e.target.value)})}>
      {run.time_labels.map((label,i)=><option key={i} value={i}>{label}</option>)}</select>
      <small>{item.timeGroup?"Change this output on any Group B map. Playback only advances Group A.":"This output stays fixed during playback."}</small></>}
    <label>Extent<select aria-label={title+" extent link"} value={item.extentGroup??(item.view?"own":"")} disabled={triptych}
      onChange={e=>{
        const view=e.target.value?ownView():undefined;
        if(!e.target.value || view) change({...item,view,extentGroup:e.target.value==="B"?"B":undefined});
      }}>
      <option value="">Linked to map 1</option><option value="B">Group B · shared window</option><option value="own">Own window</option></select></label>
    <label>Cursor<select aria-label={title+" cursor link"} value={item.cursor===false?"":item.cursor??"A"}
      onChange={e=>change({...item,cursor:e.target.value==="B"?"B":e.target.value?undefined:false})}>
      <option value="A">Group A · map 1</option><option value="B">Group B</option>
      <option value="">Independent</option></select></label>
    {!triptych && <>
      <label>Selections<select aria-label={title+" selection link"} value={item.selectionGroup??"A"}
        onChange={e=>change({...item,selectionGroup:e.target.value==="B"?"B":undefined})}>
        <option value="A">Group A · map 1</option><option value="B">Group B</option></select></label>
      <small>Sounding markers and the current region appear in the group where you picked them. Diagnostic plots are shared.</small>
      <label>Scale edits<select aria-label={title+" scale link"} value={item.scaleGroup??""}
        onChange={e=>change({...item,scaleGroup:e.target.value==="A"?"A":e.target.value==="B"?"B":undefined})}>
        <option value="">Independent</option><option value="A">Group A · map 1</option>
        <option value="B">Group B</option></select></label>
      <small>Range and palette edits apply to displayed maps with the same field and units. Auto scales each map separately.</small>
    </>}
    <small role="note">{summary}</small>
  </div>;
}
