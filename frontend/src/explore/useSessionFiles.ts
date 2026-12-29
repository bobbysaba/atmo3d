import { useEffect, useRef, useState, type Dispatch, type RefObject, type SetStateAction } from "react";
import { download, usesMotion, type MapQuery, type RunInfo } from "../shared/api";
import { surfaces } from "../shared/Layers";
import type { MapCanvas, MapLabel } from "../shared/map";
import { panelTimesUrl, read } from "./Datasets";
import { restore, settings } from "./explore";
import { MAXPIX } from "./exploreStart";
import { liveAlignment, reopen } from "./investigation";
import type { useParcels } from "./Parcels";
import { lastKey } from "./Preferences";
import type { Chart } from "./Regional";
import { applyLayout, reusableLayout } from "./reusableLayout";
import type { Sample } from "./Soundings";
import type { useTracking } from "./Tracking";
import type { Investigation } from "./useInvestigation";
import type { SceneState } from "./useSceneState";
import { loadLayout, panels, restoreFocus, saveLayout, sessionFocus, workspace, type Workspace } from "./workspace";

/** Explore files and layouts, saved and opened, and the last view of each dataset, which this browser
 * keeps for "Resume last view". */
export function useSessionFiles({
  run, q, shown, ws, setWs, setQ, views, count, storm, parcels, investigation, plotsState, refreshing, setRefreshing, map, scene,
  deferredCamera, restoring, endEdits, stopPlayback, setNotice, setDraft, setSampling, setDrawing, hideParcels, resetPlots, forget }: {
  run: RunInfo; q: MapQuery; shown: MapQuery | null; ws: Workspace; setWs: (ws: Workspace) => void; setQ: (q: MapQuery) => void;
  views: number; count: number; storm: ReturnType<typeof useTracking>; parcels: ReturnType<typeof useParcels>;
  investigation: Investigation; plotsState: [Chart[], Dispatch<SetStateAction<Chart[]>>];
  refreshing: boolean; setRefreshing: (on: boolean) => void; map: RefObject<MapCanvas | null>;
  scene: SceneState["scene"]; deferredCamera: SceneState["deferredCamera"];
  restoring: RefObject<ReturnType<typeof restore> | null>; endEdits: () => void; stopPlayback: () => void;
  setNotice: (text: string) => void; setDraft: (draft?: { label: MapLabel; t: number }) => void;
  setSampling: (on: false) => void; setDrawing: (to: null) => void; hideParcels: (maps: string[]) => void;
  resetPlots: Dispatch<SetStateAction<number>>; forget: () => void; // (forget: the undo steps)
}) {
  const {sectionOwner,sectionView,dockedLegends,separateLegends,anchors,soundings,soundingOptions,region,regionGroup,
    labels,parcelIds,parcelField,streamSelection}=investigation.state;
  const {setSectionOwner,setSectionView,setDockedLegends,setSeparateLegends,setAnchors,setSoundings,saveSoundingOptions,
    setRegion,setRegionGroup,setLabels,setParcelIds,setParcelField,setStreamSelection}=investigation;
  const [resumable, setResumable] = useState(()=>{try{return localStorage.getItem(lastKey(run.path));}catch{return null;}});
  const loadingSession=useRef<AbortController|undefined>(undefined);
  useEffect(()=>()=>loadingSession.current?.abort(),[]);

  function sessionState() {
    if (!shown || !map.current) return;
    const available=new Set(shown.parcels?.sets.flatMap(s=>s.ids));
    const ids=parcelIds.map(id=>id!==undefined && available.has(id)?id:null).filter((id,i)=>!i || id!==null);
    return {...settings(run, shown, map.current.view, deferredCamera.current??scene.current?.camera(),
      run.track_metrics && (storm.following || shown.primaryStorm!==undefined || shown.relative || panels(shown).some(p=>p.storm!==undefined || p.offset) || storm.count>1 || Object.keys(storm.current).length || usesMotion(shown) || shown.arrows==="storm" || shown.stream?.frame==="storm") ? storm.save() : undefined, views>1?saveLayout(ws):undefined),
      focus:sessionFocus(ws,sectionOwner,sectionView),
      investigation:{
        parcelCard:shown.scene && ids.some(id=>id!==null)?{ids,field:parcelField}:undefined,
        streamCard:shown.scene && shown.stream && (streamSelection.pick || streamSelection.pins.length)?streamSelection:undefined,
        times:run.times,labels,dockedLegends,separateLegends,comparison:shown.comparison,ensemble:shown.ensemble,region,regionGroup,samples:anchors,soundings,soundingOptions,charts:plotsState[0]}};

  }
  function saveExplore() {
    const state=sessionState();
    if (state) download("explore.json", new Blob([JSON.stringify(state, null, 2)], { type: "application/json" }));
  }

  function saveReusable(science:boolean) {
    try {
      const file=reusableLayout(ws,q,run,science);
      download("layout.json",new Blob([JSON.stringify(file,null,2)],{type:"application/json"}));
    } catch(e) {setNotice(String(e));}
  }

  async function loadExplore(input: File | string) {
    if(loadingSession.current) return;
    const ctrl=new AbortController();
    loadingSession.current=ctrl;
    setRefreshing(true);
    stopPlayback();
    try {
      const text = typeof input === "string" ? input : await input.text();
      const raw=JSON.parse(text);
      if(raw?.atmo3d_layout!==undefined) {
        const next=applyLayout(raw,q,run);
        if(ctrl.signal.aborted) return;
        if(next.w.ids.length<count && !confirm("This layout closes "+(count-next.w.ids.length)+" map(s) from the end. Apply it?")) return;
        endEdits();
        setSectionOwner(next.w.ids[Math.max(0,ws.ids.indexOf(sectionOwner))]??next.w.ids[0]);
        setWs(next.w);
        setQ(next.q);
        setNotice("Layout applied to "+run.name+" at "+run.time_labels[q.t]+".");
        return;
      }
      let saved;
      try { saved = restore(text, run, run.maxpix ?? MAXPIX); }
      catch (e) {
        // Another dataset's session: apply its view here on request, never its tracks.
        if ((e as Error).cause !== "other-run" || !confirm(String((e as Error).message) +
          "\n\nApply this view to the open dataset instead? Times and heights snap to the nearest. Storms, parcel sets, comparisons, regions, plots and sounding samples are left out. The file is not changed.")) throw e;
        saved = restore(text, run, run.maxpix ?? MAXPIX, true);
      }
      if (saved.query.mode==="scene")
        saved.query={...saved.query,mode:"map",scene:true,surfaces:surfaces(saved.query)};
      const folders=panels(saved.query).flatMap(p=>p.folder?[p.folder]:[]);
      if(folders.length) {
        const response=await fetch("api/datasets",{signal:ctrl.signal,cache:"no-store"});
        if(!response.ok) throw Error("Could not refresh the linked datasets.");
        const catalog=await response.json();
        const missing=folders.find(path=>!catalog.paths.includes(path));
        if(missing) throw Error("Linked dataset unavailable: "+missing);
        for(const panel of panels(saved.query)) {
          if(!panel.folder || !panel.panelEvents) continue;
          const axis=await read(panelTimesUrl(run.source,panel.folder),ctrl.signal);
          if(!axis.times.includes(panel.panelEvents[1])) throw Error("Saved event output unavailable in "+panel.folder);
        }
      }
      const fresh=workspace(1+panels(saved.query).length);
      const focus=restoreFocus(saved.layout?loadLayout(fresh,saved.layout):fresh,raw.focus);
      const state=raw.path===run.path && raw.model===run.model ? raw.investigation : undefined;
      const aligned=(state?.comparison?.alignment || state?.ensemble?.alignment) && !liveAlignment(state,q);
      if(aligned && !confirm("This investigation used server-side storm alignment. Reopen the native grids and reload the alignment tracks manually?")) return;
      if(state) await reopen(state,run,saved.query,ctrl.signal,q);
      if(ctrl.signal.aborted) return;
      setParcelIds(state?.parcelCard?.ids.map((id:number|null)=>id??undefined)??[]);
      setParcelField(state?.parcelCard?.field??"w");
      setStreamSelection(state?.streamCard??{pins:[],field:"_speed"});
      setLabels(state?.labels??[]);setDraft(undefined);
      setDockedLegends(state?.dockedLegends??false);setSeparateLegends(state?.separateLegends??false);
      setRegion(state?.region);setRegionGroup(state?.regionGroup);
      setSampling(false);
      setAnchors(state?.samples.map(({x,y,t,box,group,mode}:Sample)=>({x,y,t,box,group,mode}))??[]);
      saveSoundingOptions(state?.soundingOptions);
      setSoundings(!!state?.soundings && !!state?.samples.length);
      plotsState[1](state?.charts??[]);
      resetPlots(n=>n+1);
      endEdits();
      hideParcels([]);
      setWs(focus.workspace);
      setSectionOwner(focus.sectionOwner);setSectionView(focus.sectionView);
      stopPlayback();
      setNotice("");
      setDrawing(null);
      parcels.reset();
      storm.load(saved.storms);
      restoring.current = saved;
      forget(); // (its tracks and plots replaced the old ones, so there is nothing to step back to)
      setQ(saved.query);
      setResumable(null);
      if(aligned) setNotice("Native grids restored. Reload storm alignment tracks before interpreting differences.");
      if (saved.notes?.length) setNotice("Applied to " + run.name + ": " + saved.notes.join(", ") + ".");
    } catch (e) {
      if(!ctrl.signal.aborted) setNotice(String(e));
    } finally {
      loadingSession.current=undefined;
      setRefreshing(false);
    }
  }

  useEffect(()=>{
    if(refreshing || resumable || !shown || shown!==q || parcels.preview || storm.busy) return;
    const id=setTimeout(()=>{try{
      const state=sessionState();
      if(state) localStorage.setItem(lastKey(run.path),JSON.stringify(state));
    }catch{setNotice("Browser storage unavailable or full. Use Save Explore to keep this investigation.");}},1500);
    return ()=>clearTimeout(id);
  },[shown,q,ws,sectionOwner,sectionView,parcelIds,parcelField,streamSelection,labels,dockedLegends,separateLegends,region,regionGroup,anchors,soundings,soundingOptions,plotsState[0],resumable,refreshing,storm.busy,parcels.preview]);
  return {resumable,setResumable,saveExplore,saveReusable,loadExplore};
}
