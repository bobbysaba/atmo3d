// The 3D view's settings, in cards like a map's: one tab each for the surfaces, the volume and
// floor, the winds, and the camera. The hidden tabs stay mounted, so drafts survive.
import type { ComponentProps } from "react";
import { palettes, type MapQuery, type RunInfo } from "../shared/api";
import { FieldPicker } from "../shared/FieldPicker";
import { SurfaceEditor, surfaces } from "../shared/Layers";
import type { scene as makeScene } from "./scene";

export const sceneParts=(q:MapQuery)=>[{key:"surfaces",label:"Surfaces",note:surfaces(q).length},
  {key:"volume",label:"Volume & floor",note:+!!q.volume+ +!!q.floor},{key:"winds",label:"Winds",note:+!!q.arrows+ +!!q.stream},
  {key:"camera",label:"Camera"}];

/** A number kept when the box is left or Enter is pressed; a bad entry goes back. */
function NumberBox({value,keep,...input}:{value?:number; keep:(n?:number)=>void} & Omit<ComponentProps<"input">,"value">) {
  return <input key={value} type="number" step="any" defaultValue={value} {...input}
    onKeyDown={e=>{if(e.key==="Enter") {e.preventDefault();e.currentTarget.blur();}}}
    onBlur={e=>{
      const el=e.currentTarget;
      if(!el.reportValidity()) {el.value=String(value??"");return;}
      const next=el.value===""?undefined:el.valueAsNumber;
      if(next!==value) keep(next);
    }}/>;
}

export function SceneSettings({part,q,setQ,run,frames,fields,inset,setInset,view,redrawArea,seeding,drawSeedBox,stopDrawing}:{
  part:string; q:MapQuery; setQ:(q:MapQuery)=>void; run:RunInfo; frames?:string[]; fields:RunInfo["fields"];
  inset:boolean; setInset:(on:boolean)=>void;
  view:()=>ReturnType<typeof makeScene>|null; redrawArea:()=>void;
  seeding:boolean; drawSeedBox:()=>void; stopDrawing:()=>void; // seeding: a seed box is being drawn
}) {
  const stream=q.stream, winds=!!run.wind_frames?.length;
  const flow=(patch:Partial<NonNullable<MapQuery["stream"]>>)=>setQ({...q,stream:{...stream!,...patch}});
  return <div className="scene-section">
    <div className="part" hidden={part!=="surfaces"}><SurfaceEditor q={q} run={run} update={setQ}/></div>
    <div className="part" hidden={part!=="volume"}>
    {run.scene_layers && <details className="layer-card"><summary>Volume · {q.volume?.field??"Off"}</summary><div className="layer">
      <div className="picked">Field <FieldPicker fields={fields} title="Volume" value={q.volume?.field??""} off choose={field=>setQ({...q,
        volume:field?{field,opacity:q.volume?.opacity??.8}:undefined})}/></div>
      {q.volume && <label>Opacity (0–1)<NumberBox min={0} max={1} required value={q.volume.opacity}
        keep={opacity=>setQ({...q,volume:{...q.volume!,opacity:opacity!}})}/></label>}
      {q.volume && <>
        <label>Colors<select value={q.volume.cmap??""} onChange={e=>setQ({...q,volume:{...q.volume!,cmap:e.target.value||undefined}})}>
          <option value="">Field default</option>{palettes.map(p=><option key={p} value={p}>{p}</option>)}</select></label>
        <form key={q.volume.field+q.volume.range} className="layer" onSubmit={e=>{
          e.preventDefault();
          const f=new FormData(e.currentTarget), low=f.get("low"), high=f.get("high");
          const high_=e.currentTarget.elements.namedItem("high") as HTMLInputElement;
          const bad=(low==="")!==(high==="") || (low!=="" && !(Number(low)<Number(high)));
          high_.setCustomValidity(bad?"Give both, with the minimum below the maximum, or leave both empty.":"");
          if(high_.reportValidity()) setQ({...q,volume:{...q.volume!,range:low===""?undefined:[Number(low),Number(high)]}});
        }} onInput={e=>(e.currentTarget.elements.namedItem("high") as HTMLInputElement).setCustomValidity("")}>
          <label>Range min<input name="low" type="number" step="any" placeholder="Auto" defaultValue={q.volume.range?.[0]}/></label>
          <label>Range max<input name="high" type="number" step="any" placeholder="Auto" defaultValue={q.volume.range?.[1]}/></label>
          <button>Apply range</button>
        </form>
        <small>Values fade out toward the bottom of the range (toward 0 for a signed field).</small>
      </>}
    </div></details>}
    <details className="layer-card"><summary>Floor fill · {q.floor??"Off"}</summary><div className="layer">
      <div className="picked">Field <FieldPicker fields={run.fields} title="Floor" value={q.floor??""} off choose={floor=>setQ({...q,floor:floor||undefined})}/></div>
      {run.fields.find(f=>f.name===q.floor)?.ndim===3 && <><label>Height of the field (km AGL)<NumberBox min={0} max={40} placeholder="Lowest level" value={q.floorZ}
        keep={floorZ=>setQ({...q,floorZ:floorZ||undefined})}/></label>
      <small>The values at this height, drawn on the ground.</small></>}
    </div></details>
    </div>
    <div className="part" hidden={part!=="winds"}>
    {run.scene_layers && winds && <details className="layer-card">
      <summary>Surface arrows · {q.arrows?q.arrows+"-relative":"Off"}</summary><div className="layer">
      <label>Lowest-level wind<select value={q.arrows??""} onChange={e=>setQ({...q,arrows:e.target.value||undefined})}>
        <option value="">Off</option>
        {frames?.map(frame=><option key={frame} value={frame}>{frame}-relative</option>)}
      </select></label>
      {q.arrows && <><label>Reference arrow (m/s)<NumberBox min="0.01" placeholder="20" value={q.arrowRef}
        keep={arrowRef=>setQ({...q,arrowRef})}/></label>
      <small>Lower speeds make arrows longer. Clear to use 20 m/s.</small></>}
    </div></details>}
    {run.streamlines && <details className="layer-card">
      <summary>Streamlines · {stream?stream.frame+"-relative":"Off"}</summary><div className="layer">
      <label><input type="checkbox" checked={!!stream} onChange={e=>{
        stopDrawing();
        setQ({...q,stream:e.target.checked ? {frame:run.wind_frames![0],n:12,z:1}:undefined});
      }}/>Draw streamlines</label>
      {stream && <>
        <form className="stream-seeds" key={JSON.stringify(stream)} onSubmit={e=>{
          e.preventDefault();
          const f=new FormData(e.currentTarget);
          flow({frame:String(f.get("frame")),n:Number(f.get("n")),z:Number(f.get("z"))});
        }}>
          <label>Wind<select aria-label="3D wind frame" name="frame" defaultValue={stream.frame}>
            {frames?.map(frame=><option key={frame} value={frame}>{frame}-relative</option>)}
          </select></label>
          <label>Seeds per side<input type="number" name="n" required min={2} max={24} defaultValue={stream.n}/></label>
          <label>Seed height (km AGL)<input type="number" name="z" required min={0} max={q.ztop??15} step="any" defaultValue={stream.z}/></label>
          <button>Update streamlines</button>
        </form>
        <div>Seed area: {stream.box?"box":"whole region"}{" "}
          <button onClick={drawSeedBox}>{seeding?"Cancel box":"Draw seed box"}</button>
          {stream.box && <button onClick={()=>{stopDrawing(); flow({box:undefined});}}>Whole region</button>}</div>
      </>}
    </div></details>}
    {!(run.scene_layers && winds) && !run.streamlines && <small>This dataset has no 3D winds to draw.</small>}
    </div>
    <div className="part" hidden={part!=="camera"}>
    <details className="layer-card"><summary>View</summary><div className="layer">
      {(["top","south","east"] as const).map(from=><button key={from} onClick={()=>view()?.look(from)}>
        {from==="top"?"Top":"From "+from}</button>)}
      <button onClick={()=>view()?.reset()}>Reset camera</button>
      <small>The camera stays put through field, time and threshold changes.</small>
    </div></details>
    <details className="layer-card"><summary>Height · to {q.ztop??15} km{(q.exag??1)!==1 && " · ×"+q.exag}</summary><div className="layer">
      <label>Top (km)<NumberBox min={1} max={40} placeholder="15" value={q.ztop} keep={ztop=>setQ({...q,ztop,
        stream:q.stream && {...q.stream,z:Math.min(q.stream.z,ztop??15)}})}/></label>
      <label>Vertical exaggeration (×)<NumberBox min={0.1} max={20} placeholder="1" value={q.exag} keep={exag=>setQ({...q,exag})}/></label>
      <small>Exaggeration stretches the drawing only: heights you read stay true.</small>
    </div></details>
    <details className="layer-card"><summary>3D area · {q.sceneBox?"box":"whole domain"}</summary><div className="layer">
      <button onClick={redrawArea}>Redraw 3D area</button>
      <label><input type="checkbox" checked={inset} onChange={e=>setInset(e.target.checked)}/>Inset map</label>
    </div></details>
    <details className="layer-card"><summary>Lighting</summary>
      <form className="layer lighting" onInput={e=>{
        const f=new FormData(e.currentTarget), n=(k:string)=>Number(f.get(k));
        view()?.lighting(n("direct"),n("ambient"),n("azimuth"),n("elevation"));
      }}>
        {/* (defaults: the scene's own light, from the south-southeast at 53°) */}
        <label>Direct<input type="range" name="direct" min={0} max={6} step={0.1} defaultValue={3}/></label>
        <label>Ambient<input type="range" name="ambient" min={0} max={3} step={0.1} defaultValue={1}/></label>
        <label>Light from<input type="range" name="azimuth" min={0} max={359} step={1} defaultValue={153}/></label>
        <label>Elevation<input type="range" name="elevation" min={5} max={90} step={1} defaultValue={53}/></label>
      </form></details>
    </div>
  </div>;
}
