import { Activity } from "./Activity";
import type { RunInfo } from "../shared/api";
import { FieldPicker } from "../shared/FieldPicker";
import { Hovered, type HoverStore } from "./hover";
import { Items, type Item } from "./Items";

/** Below the maps: the items tray, background activity, what the armed tool expects next,
 * notices and the pointer readout. */
export function StatusBar({items,performance,trackBusy,parcelsBusy,swath,offline,err,timeFailed,retry,trackError,parcelError,reveal,
  sampling,toolHint,wholeDomain,drawingPrompt,sectionFields,chooseSectionField,fillNot3d,measure,hover,notice,active,inspecting,inspect}:{
  items:Item[]; performance:()=>void;
  trackBusy:boolean; parcelsBusy:boolean;
  swath?:{stage:string;cancel:()=>void};   // (a swath loading)
  offline:boolean; err:string; timeFailed:boolean; retry:()=>void;
  trackError:boolean; parcelError:boolean; reveal:(card:string)=>void;
  sampling:boolean|"region"|"track"|"scene"|"label"|"tool"; toolHint?:string; wholeDomain:()=>void;
  drawingPrompt?:string;                    // (a section or seed box being drawn)
  sectionFields?:RunInfo["fields"];          // (a section with no field yet: choose one)
  chooseSectionField:(name:string)=>void; fillNot3d:boolean;
  measure:null|number[]; hover:HoverStore; notice:string; active:string;
  inspecting:boolean; inspect:()=>void;
}) {
  return <div className="status">
    <Items items={items}/>
    <button title="Show rendering times, cache and memory use" onClick={performance}>Performance</button>
    <div id="activity" aria-label="Background activity"/>
    {trackBusy&&<Activity label="Updating track"/>}
    {parcelsBusy&&<Activity label="Reading native parcels"/>}
    {swath&&<Activity label={"Swath · "+(swath.stage||"loading")} cancel={swath.cancel} stopLabel="Cancel swath"/>}
    {offline && <b role="status">Service connection lost · reconnecting (maps already drawn stay usable)</b>}
    {err && <button title={err} onClick={retry}>{timeFailed?"Output failed":"Map update failed"} · Retry</button>}
    {trackError&&<button onClick={()=>reveal(".tracking")}>Track error · Details</button>}
    {parcelError&&<button onClick={()=>reveal(".parcels")}>Parcel error · Details</button>}
    {sampling==="label" && <b>Click a map to place a label · Esc to cancel</b>}
    {sampling==="tool" && <b>{toolHint} · Esc to finish</b>}
    {sampling==="region" && <b>Drag an analysis region on the map · Esc to cancel</b>}
    {sampling==="scene" && <><b>Drag a box on the map for 3D · Esc cancels</b>
      <button onClick={wholeDomain}>Whole domain</button></>}
    {sampling===true && <b>Click for a point sounding or drag to average a box · Esc to finish</b>}
    {sectionFields && <span className="section-choice"><b>Section field</b>
      <FieldPicker fields={sectionFields} title="Section field" value="" choose={chooseSectionField}/>
      {fillNot3d && <small>The map fill is not a plain 3D field.</small>}</span>}
    {drawingPrompt && <b>{drawingPrompt} on the map · Esc to cancel</b>}
    {measure && <Hovered store={hover}>{hover=>{
      const [a,b,c=hover?.x,d=hover?.y]=measure;
      if(a===undefined) return <b>Measure: click A on the map · Esc to finish</b>;
      if(c===undefined || d===undefined) return <b>Measure: click B</b>;
      const km=Math.hypot(c-a,d-b), bearing=(Math.atan2(c-a,d-b)*180/Math.PI+360)%360;
      return <b>{measure.length===4?"":"→ "}{km.toFixed(2)} km · {bearing.toFixed(0)}° from grid north{measure.length===4?" · click to start again":""}</b>;
    }}</Hovered>}
    {notice && <span>{notice}</span>}
    <Hovered store={hover}>{hover=>hover ? <span className="readout"><b>{hover.x.toFixed(2)}, {hover.y.toFixed(2)} km</b>   {hover.text}</span>
           : <span className="readout">Left/Right time · Up/Down {active} level · drag pans · wheel zooms · double-click resets · ? lists all shortcuts</span>}</Hovered>
    <button className="inspect" aria-pressed={inspecting} onClick={inspect}>Inspect · Esc</button>
  </div>;
}
