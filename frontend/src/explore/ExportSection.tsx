// The inspector's Export section: Save/Load Explore, the Figures JSON and the map PNG.
import { useEffect, useRef, useState } from "react";
import { DEMO_WHY, isDemo } from "../shared/api";
import type { SendTo } from "../shared/sending";
import type { Figure } from "../studio/studio";

/** A view sent to Figures: as a new figure, or into the open one. again: changes when that may have. */
function SendToFigures({target,disabled,again,plots,send}:{
  target:string;disabled:boolean;again:unknown;plots?:string[];send:(to:SendTo,rev:number|undefined,plot:number)=>Promise<void>;
}) {
  const [figure,setFigure]=useState<Figure>();
  const [to,setTo]=useState<SendTo>("new");
  const [plot,setPlot]=useState(0);
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    const stop=new AbortController();
    fetch("api/studio/doc",{cache:"no-store",signal:stop.signal}).then(async r=>{if(r.ok) setFigure(await r.json());}).catch(()=>{});
    return ()=>stop.abort();
  },[again]);
  const panels=figure?.panels??[];
  const goes=typeof to==="number" && !panels.some(p=>p.id===to) || !panels.length?"new":to;
  return <>
    {plots && <label>Plot <select value={plot} onChange={e=>setPlot(Number(e.target.value))}>
      {plots.map((label,i)=><option key={i} value={i}>{label}</option>)}</select></label>}
    <label>As <select value={goes} onChange={e=>setTo(/^\d+$/.test(e.target.value)?Number(e.target.value):e.target.value as SendTo)}>
      <option value="new">A new figure</option>
      {!!panels.length && <option value="add">A new panel in the open figure</option>}
      {panels.map(p=><option key={p.id} value={p.id}>
        {p.sent===target?`Refresh panel ${p.letter}, sent from ${target}`:`In place of panel ${p.letter} · ${p.title||p.kind}`}</option>)}
    </select></label>
    <button disabled={disabled||busy} title="A copy of what is shown now. Undo in Figures brings back what it replaces"
      onClick={()=>{setBusy(true);void send(goes,figure?.rev,plots&&plot<plots.length?plot:0).finally(()=>setBusy(false));}}>Send {target} to Figures</button>
  </>;
}

export function ExportSection({solo,canSave,save,saveLayout,load,refreshing,figure,toFigures,png,targets,target,choose,capture}:{
  solo:boolean; canSave:boolean; save:()=>void; saveLayout?: (science:boolean)=>void; load:(file:File)=>void; refreshing:boolean;
  targets:string[];target:string;choose:(name:string)=>void;capture:(name:string,pin:boolean)=>void;
  figure?:{disabled:boolean;reason?:string;label:string;run:()=>void}; toFigures?:Parameters<typeof SendToFigures>[0]&{reason?:string}; png:{disabled:boolean;missing:boolean;label?:string;run:()=>void};
}) {
  const [science,setScience]=useState(true);
  const file=useRef<HTMLInputElement>(null);
  return <div className="export-section">
    <strong>Save and restore</strong>
    {solo&&<small>Solo is a preview. Show all fills to export.</small>}
    <button onClick={save} disabled={!canSave}>Save Explore</button>
    <details className="layer-card"><summary>Reusable layout</summary>
      <label><input type="checkbox" checked={science} onChange={e=>setScience(e.target.checked)}/>Include scientific settings</label>
      <small>{science?"Save map layers, levels, colour scales and 3D surfaces.":"Save only the arrangement and panel sizes."} Load on the open run at its current time. Use Save Explore for datasets and selections.</small>
      <button disabled={!canSave || !saveLayout} onClick={()=>saveLayout?.(science)}>Save layout</button>
      {!saveLayout && <small>Leave the three-map comparison to save a reusable layout.</small>}
    </details>
    <button disabled={refreshing} onClick={() => file.current?.click()}>Load Explore or layout</button>
    <input hidden ref={file} type="file" accept=".json" onChange={e => {
      const selected = e.target.files?.[0];
      e.target.value = "";
      if (selected) load(selected);
    }} />
    <strong>Images and references</strong>
    <label>View <select value={target} onChange={e=>choose(e.target.value)}>
      {targets.map(name=><option key={name} value={name}>{name==="Section"?"Cross-section":name}</option>)}
    </select></label>
    <button disabled={png.disabled || png.missing} onClick={()=>capture(target,false)}>Selected view PNG</button>
    <button disabled={png.disabled || png.missing} onClick={()=>capture(target,true)}>Pin visible reference</button>
    <small>Pinning replaces the previous image. It lasts until you reload or leave Explore.</small>
    <button disabled={png.disabled} onClick={()=>capture("Layout",false)}>Visible layout PNG</button>
    {png.label && <button onClick={png.run} disabled={png.disabled || png.missing}>{png.label}</button>}
    {isDemo() && (toFigures || figure) && <><strong>Figures</strong><small>{DEMO_WHY}</small></>}
    {toFigures && !isDemo() && <>
      <strong>Figures</strong>
      {toFigures.reason && <small>{toFigures.reason}</small>}
      <SendToFigures key={target} {...toFigures}/>
    </>}
    {figure && !isDemo() && <>
      <button onClick={figure.run} disabled={figure.disabled}
        title="Save this map as an editable Figures document">{figure.label}</button>
    </>}
  </div>;
}
