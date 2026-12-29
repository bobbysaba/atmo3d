import type { Level as LevelValue } from "../shared/level";
import { lazy, Suspense, useEffect, useRef, type RefObject } from "react";
import type { MapQuery, RunInfo } from "../shared/api";
import type { HoverStore } from "./hover";
import type { View } from "../shared/map";
import { Follow } from "./MapMarks";
import { ParcelCard } from "./ParcelCard";
import { pickParcel } from "../shared/parcelData";
import type { useParcels } from "./Parcels";
import { zoomKey } from "./plotZoom";
import { around, SceneInset } from "./SceneInset";
import type { StreamSelection } from "./StreamlineCard";

const StreamlineCard = lazy(() => import("./StreamlineCard").then(m => ({default:m.StreamlineCard})));

const MISSED = "No streamline under the pointer.";
const unmiss = (text:string) => text===MISSED ? "" : text;

type SceneView = ReturnType<typeof import("./scene").scene>;

/** The 3D view: its canvas (hover reads heights, a click picks a parcel or streamline), the
 * map inset, the parcel and streamline cards and the badge. The scene itself is drawn by Explore. */
export function ScenePane({run,canvas,scene,frame,shown,q,owner,setHover,parcels,parcelIds,setParcelIds,parcelField,setParcelField,
  streamSelection,setStreamSelection,notice,inspect,inset,moves,mapCanvas,mapView,revision,storm,surface,planesHidden,err,stage,levelLabel}:{
  run:RunInfo;
  canvas:RefObject<HTMLCanvasElement|null>; scene:RefObject<SceneView|null>;
  frame?:MapQuery;              // (what the 3D view shows)
  shown:MapQuery|null; q:MapQuery; owner:number;
  setHover:HoverStore["set"];
  parcels:ReturnType<typeof useParcels>;
  parcelIds:(number|undefined)[]; setParcelIds:React.Dispatch<React.SetStateAction<(number|undefined)[]>>;
  parcelField:string; setParcelField:(field:string)=>void;
  streamSelection:StreamSelection; setStreamSelection:React.Dispatch<React.SetStateAction<StreamSelection>>;
  notice:React.Dispatch<React.SetStateAction<string>>; inspect:()=>void;
  inset:boolean; moves:Set<()=>void>; mapCanvas:HTMLCanvasElement|null; mapView?:View; revision:number;
  storm?:RunInfo["extent"];      // (where the drawn surfaces are)
  surface:string; planesHidden:boolean; err:string; stage:string; levelLabel:(k:LevelValue)=>string;
}) {
  const press=useRef<[number,number]>(undefined);
  const streams=!!frame?.stream;
  useEffect(()=>streams?()=>notice(unmiss):undefined,[streams,notice]);  // (streamlines off, or the view closed)
  return <div className="scene">
    <canvas ref={canvas} title="Click a streamline to sample it or a parcel head or path for its history"
      tabIndex={0} aria-label="3D view. Plus and minus zoom, 0 resets the camera."
      onDoubleClick={()=>scene.current?.reset()}
      onKeyDown={e=>{
        const f=zoomKey(e);
        if(f===undefined) return;
        e.preventDefault();
        if(f) scene.current?.zoom(f); else scene.current?.reset();
      }}
      onPointerLeave={()=>setHover(null)}
      onPointerMove={e=>{
        if(e.buttons || frame!==shown) {setHover(null);return;}
        const r=e.currentTarget.getBoundingClientRect();
        const point=scene.current?.probe((e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height);
        setHover(point?{...point,in3D:true,sectionMap:owner,text:"z "+point.z!.toFixed(2)+" km"}:null);
      }}
      onPointerDown={e=>{press.current=[e.clientX,e.clientY];e.currentTarget.focus({preventScroll:true});}}
      onPointerCancel={()=>{press.current=undefined;}}
      onPointerUp={e=>{
        const p=press.current, geometry=frame===shown?parcels.geometry:undefined, view=scene.current;
        press.current=undefined;
        if(!p || !view || Math.hypot(e.clientX-p[0],e.clientY-p[1])>4) return;
        const r=e.currentTarget.getBoundingClientRect(), x=e.clientX-r.left, y=e.clientY-r.top;
        const id=geometry && pickParcel(geometry,view.project,x,y);
        if(id!==undefined) {
          setParcelIds(prev=>[prev.slice(1).includes(id)?undefined:id,...prev.slice(1)]);
        } else if(frame?.scene && frame.stream) {
          const hit=view.pickStreamline(x,y);
          if(hit) {setStreamSelection(prev=>({...prev,pick:hit.seed}));notice(unmiss);}
          else notice(MISSED);
        } else if(geometry) notice("No parcel under the pointer.");
      }}/>
    {inset && frame?.scene && <Follow moves={moves}>{()=>
      <SceneInset extent={around(run.extent,frame.sceneBox??storm??run.extent)} box={frame.sceneBox??run.extent} mapCanvas={mapCanvas} view={mapView} revision={revision}/>}</Follow>}
    <div className="sceneCards">
    {frame===shown && !!parcelIds.length && <ParcelCard choice={parcelField} choose={setParcelField} p={parcels} ids={parcelIds} change={setParcelIds} stop={inspect}/>}
    {frame?.scene && frame.stream && scene.current &&
      <Suspense fallback={null}>
        <StreamlineCard key={run.source} selection={streamSelection} change={setStreamSelection} run={run} shown={frame} view={scene.current}/>
      </Suspense>}
    </div>
    <div className="badge">{frame?.scene ? surface : "3D"}
      {planesHidden && <div>Section planes hidden · different output time</div>}
      {!err && frame!==q && <div className="pending">Loading {run.time_labels[q.t]}{stage?" · "+stage:""}…</div>}
      {frame?.arrows && (frame.arrows!=="storm" || frame.motion) && <div>Wind · {frame.arrows}-relative · {levelLabel(0)} · Ref. {frame.arrowRef??20} m/s</div>}
    </div>
  </div>;
}
