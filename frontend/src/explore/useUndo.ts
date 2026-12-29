import { useEffect, useState, type Dispatch, type RefObject, type SetStateAction } from "react";
import type { MapQuery, RunInfo } from "../shared/api";
import type { restore } from "./explore";
import { record, steps as undoable, undo, type Moment, type Trail } from "./history";
import type { useParcels } from "./Parcels";
import type { useTracking } from "./Tracking";
import type { Investigation } from "./useInvestigation";
import type { Canvases } from "./useMapCanvases";
import type { SceneState } from "./useSceneState";
import { tileOf, type Tile, type Workspace } from "./workspace";

/** Undo and redo: recording a step once everything is still, and going back to one. */
export function useUndo({
  base, q, shown, ws, setWs, setQ, run, playing, refreshing, err, storm, parcels, investigation, canvases, sceneState,
  sceneTile, restoring, windowNow, endEdits, setNotice, resetSoundings }: {
  base: MapQuery; q: MapQuery; shown: MapQuery | null; ws: Workspace; setWs: (ws: Workspace) => void; setQ: (q: MapQuery) => void;
  run: RunInfo; playing: boolean; refreshing: boolean; err: string; storm: ReturnType<typeof useTracking>;
  parcels: ReturnType<typeof useParcels>; investigation: Investigation; canvases: Canvases; sceneState: SceneState;
  sceneTile?: Tile; restoring: RefObject<ReturnType<typeof restore> | null>; windowNow: () => MapQuery["view"];
  endEdits: () => void; setNotice: (text: string) => void; resetSoundings: Dispatch<SetStateAction<number>>;
}) {
  const {sectionOwner,sectionView,dockedLegends,separateLegends,anchors,soundings,soundingOptions,region,regionGroup,
    labels,parcelIds,parcelField,streamSelection}=investigation.state;
  const {setSectionOwner,setSectionView,setDockedLegends,setSeparateLegends,setAnchors,setSoundings,saveSoundingOptions,
    setRegion,setRegionGroup,setLabels,setParcelIds,setParcelField,setStreamSelection}=investigation;
  const {map,framing,settle,full,reshape,place,drawSoon,setViewRevision}=canvases;
  const {scene,camera,setCamera,deferredCamera}=sceneState;
  // Undo and redo (history.ts): what a step puts back, recorded once everything is still and drawn.
  const [trail,setTrail]=useState<Trail<ReturnType<typeof moment>>>();
  function moment(pending=false) {
    return {q:pending && settle.current!==undefined?{...base,view:windowNow()}:base,ws,camera,
      window:map.current && {...map.current.view},framing:framing.current,
      ...investigation.state} satisfies Moment & Record<string,unknown>;
  }
  useEffect(()=>setTrail(undefined),[run.source]);
  useEffect(()=>{
    if(playing || refreshing || parcels.preview || (shown!==q && !err)) return;
    const id=setTimeout(()=>{const now=moment();setTrail(t=>record(t,now));},300);
    return ()=>clearTimeout(id);
  },[base,ws,camera,sectionOwner,sectionView,dockedLegends,separateLegends,anchors,soundings,soundingOptions,region,regionGroup,
    labels,parcelIds,parcelField,streamSelection,run.source,playing,refreshing,parcels.preview,shown,q,err]);
  const can=undoable(trail);
  function travel(step:typeof undo) {
    if(refreshing || parcels.preview || parcels.busy || storm.busy) {
      setNotice("Finish the parcel preview or wait for loading before undoing.");
      return;
    }
    const next=trail && step(record(trail,moment(true)));
    if(!next) return;
    const m=next.present, view=m.window;
    endEdits();settle.current=undefined;setNotice("");
    let query=m.q;
    framing.current=m.framing;
    if(map.current && (m.framing || view)) map.current.view=m.framing?full(m.framing==="fill"):reshape(view!);
    // A followed storm has moved the window since: go to the recorded one, without a second shift.
    if(storm.following && query!==base && query.view && view && !m.framing) {
      query={...query,view:[view.x0,view.x1,view.y0,view.y1]};
      restoring.current={query};
    }
    if(query.scene && m.camera) {
      const live=scene.current && base.scene && base.sceneBox===query.sceneBox && sceneTile?.id===tileOf(m.ws,"scene")?.id;
      if(live) scene.current!.place(m.camera); else deferredCamera.current=m.camera;
    }
    setQ(query);setWs(m.ws);setCamera(m.camera);
    setSectionOwner(m.sectionOwner);setSectionView(m.sectionView);
    setDockedLegends(m.dockedLegends);setSeparateLegends(m.separateLegends);
    setAnchors(m.anchors);setSoundings(m.soundings);
    if(JSON.stringify(m.soundingOptions)!==JSON.stringify(soundingOptions)) {
      saveSoundingOptions(m.soundingOptions);resetSoundings(n=>n+1);
    }
    setRegion(m.region);setRegionGroup(m.regionGroup);setLabels(m.labels);
    setParcelIds(m.parcelIds);setParcelField(m.parcelField);setStreamSelection(m.streamSelection);
    setTrail({...next,present:{...m,q:query}});
    drawSoon(place(true));
    setViewRevision(n=>n+1);
  }
  return {can,travel,forgetSteps:()=>setTrail(undefined)};
}
