import type { ReactNode } from "react";
import type { RunInfo } from "../shared/api";
import { Grip, Tool } from "./Shell";
import { packageCard, TOOLS } from "./inspectorCards";

/** On the selected map: the Explore tool rail, the quick fill controls while the inspector is
 * closed, and zoom / Fit / Fill. Each tool's state and action come from Explore. */
export function MapRail({run,volumes,analysis,card,inspecting,measuring,labelling,sectioning,picking,scene,choosingScene,
  canSample,framing,quick,pan,measure,label,reveal,section,soundings,toggleScene,navigate}:{
  run:RunInfo;
  volumes:boolean;          // (3D fields that sections and 3D can sample)
  analysis:boolean;         // (swath & expression offered)
  card?:string;             // (the inspector card open, if the inspector is)
  inspecting:boolean; measuring:boolean; labelling:boolean; sectioning:boolean; picking:boolean;
  scene:boolean; choosingScene:boolean; canSample:boolean;
  framing:"fit"|"fill"|null;
  quick?:ReactNode;
  pan:()=>void; measure:()=>void; label:()=>void; reveal:(card:string)=>void; section:()=>void;
  soundings:()=>void; toggleScene:()=>void; navigate:(f:number,crop?:boolean)=>void;
}) {
  return <>
    <nav className="bar floating rail" aria-label="Explore tools">
      <Grip/>
      <Tool label="Pan and inspect" path="M12 2V22M2 12H22M9 5L12 2L15 5M9 19L12 22L15 19M5 9L2 12L5 15M19 9L22 12L19 15"
        active={inspecting} onClick={pan}/>
      <Tool label={measuring?"Stop measuring":"Measure distance"} path="M3 17L17 3L21 7L7 21ZM7 13L9 15M10 10L12 12M13 7L15 9"
        active={measuring} onClick={measure}/>
      <Tool label={labelling?"Cancel label":"Add map label"} path="M4 7V4H20V7M12 4V20M8 20H16"
        active={labelling} disabled={!canSample} onClick={label}/>
      {volumes && <Tool label={sectioning?"Cancel drawing":"Cross section"} path="M3 19L21 5M3 14V19H8M16 5H21V10"
        active={sectioning} onClick={section}/>}
      {run.capabilities.soundings && <Tool label={picking?"Done picking":"Soundings"} path="M3 2V21H22M5 18L13 7L10 5M12 19L19 12L16 9"
        active={picking} disabled={!canSample} onClick={soundings}/>}
      {volumes && <Tool label={scene?"Close 3D view":choosingScene?"Cancel 3D":"3D view"}
        path="M12 2L21 7V17L12 22L3 17V7ZM3 7L12 12L21 7M12 12V22" active={scene || choosingScene} onClick={toggleScene}/>}
      {run.track_metrics && <Tool label={TOOLS[".tracking"]} path="M3 19Q6 3 12 12T21 4M16 4H21V9" active={card===".tracking"} onClick={()=>reveal(".tracking")}/>}
      {run.capabilities.grid && <Tool label={TOOLS[".regional"]} path="M2 20H22M3 16L8 8L13 14L21 4" active={card===".regional"} onClick={()=>reveal(".regional")}/>}
      {run.native_parcels && <Tool label={TOOLS[".parcels"]} path="M2 20Q18 19 19 3M3 15Q12 13 4 5M3 9L7 4" active={card===".parcels"} onClick={()=>reveal(".parcels")}/>}
      {analysis && <Tool label={TOOLS[".analysis"]} path="M3 17L12 3H21L12 17ZM3 21H12L21 7" active={card===".analysis"} onClick={()=>reveal(".analysis")}/>}
      {run.capabilities.pdecomp!==undefined && <Tool label={TOOLS[".pressure"]} path="M2 12A10 7 0 1 0 22 12A10 7 0 1 0 2 12M7 12A5 3 0 1 0 17 12A5 3 0 1 0 7 12" active={card===".pressure"} onClick={()=>reveal(".pressure")}/>}
      {run.tools.map(tool=><Tool key={tool.key} label={tool.label} path={tool.icon} active={card===packageCard(tool.key)} onClick={()=>reveal(packageCard(tool.key))}/>)}
    </nav>
    {quick && <div className="bar floating quick"><Grip/>{quick}</div>}
    <div className="bar floating navigation">
      <Grip/>
      <button aria-label="Zoom out" title="Zoom out (−)" onClick={()=>navigate(1.3)}>−</button>
      <button aria-label="Zoom in" title="Zoom in (+)" onClick={()=>navigate(1/1.3)}>+</button>
      <button title="Show the entire domain (0 or double-click)" aria-pressed={framing==="fit"} onClick={()=>navigate(0)}>Fit</button>
      <button title="Fill frame, cropping domain edges" aria-pressed={framing==="fill"} onClick={()=>navigate(0,true)}>Fill</button>
    </div>
  </>;
}
