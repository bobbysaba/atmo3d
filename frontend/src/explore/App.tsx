import {SoundingSplit} from "./Split";
import {needsView,sectionOutput,promotionError,defaultSectionView,addTile,arrangement,fit as fitPanels,loadLayout,MAX_PANELS,panels,removeTile,saveLayout,swap,TILE_KINDS,tileOf,total,where,workspace,changeView,moveView,type TileKind} from "./workspace";
import {dropTarget,type Drop,type DropAt} from "./ViewMove";
import {paneStyle,place as placeViews} from "../shared/layoutTree";
import {SplitBars} from "../shared/SplitTree";
import {createPortal} from "react-dom";
import {resetPosition} from "./Shell";
import {InspectorHead} from "./Inspector";
import {CROSS,LAYERS,SCENE,TOOLS,packageCard,sectionOf,shownCard,shownPart} from "./inspectorCards";
import {AlsoShow,setMapContours,type Copied,type Target} from "./AlsoShow";
import {sceneParts,SceneSettings} from "./SceneSettings";
import {ExportSection} from "./ExportSection";
import {SettingsSection} from "./SettingsSection";
import {Annotation} from "./Annotation";
import {ends,type Cut} from "./transects";
import {Follow,MapMarks,Transect} from "./MapMarks";
import {Hovered,HoverStore} from "./hover";
import {Help,type Place} from "./Help";
import {zoomKey} from "./plotZoom";
import {TopBar} from "./TopBar";
import {FillAnalysis} from "./Analysis";
import {moveLine,relativeLine,Tracking,useTracking} from "./Tracking";
import {Regional,type Chart} from "./Regional";
import {Pressure} from "./Pressure";
import {Soundings,sampleAt,type Sample} from "./Soundings";
import { Parcels, useParcels } from "./Parcels";
import { highlightParcels } from "../shared/parcelData";
import { Level } from "../shared/Level";
import { levelText, stepLevel, type Level as LevelValue } from "../shared/level";
import { sceneFields, sceneDefaults } from "../shared/Layers";
import { FIELDS_EVENT, FieldPicker, knownOff } from "../shared/FieldPicker";
import { Scale } from "../shared/Scale";
import type { Panel, Bounds, Contour } from "../shared/api";
import { Legend, sameScale } from "./Legend";
import { rememberDataset } from "./Datasets";
import { Section, SectionSettings, sectionParts } from "./Section";
import { restore } from "./explore";
import { corner, FULL, initialQuery, nearest, params, targetOf, TILE_NAMES } from "./exploreStart";
import { usePreload } from "./preload";
import { PinnedReference } from "./PinnedReference";
import { MapRail } from "./MapRail";
import { PackageTool } from "./PackageTool";
import { ScenePane } from "./ScenePane";
import { StatusBar } from "./StatusBar";
import { loadPrefs, Performance, savePrefs, type Prefs } from "./Preferences";
import { makeLeader, changePanel, validLayout, panelQuery, updatePanel, contourList } from "./workspace";
import { loadGroups, saveGroups, type LayerGroup } from "./layerGroups";
import { plotChoices } from "../shared/sending";
import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { hasVolumes, panelTime, checkSource, keepSource, startDemo, tabSource, knownTracked, usesMotion, windList, type MapQuery, type RunInfo } from "../shared/api";
import { playDelay, playStep } from "./latest";
import { playable, Timeline } from "./Timeline";
import { type MapLabel } from "../shared/map";
import * as timing from "./timing";
import { useMapNavigation } from "./useMapNavigation";
import { useExports } from "./useExports";
import { summary, mapLinks, partners } from "./links";
import {itemTray} from "./itemTray";
import {LayersCard} from "./LayersCard";
import {MapBadge} from "./MapBadge";
import {mapPointer,usePointing} from "./mapPointer";
import {KindMenu,PaneHead,TilePane} from "./PaneHead";
import {useFrames,type MapResult} from "./useFrames";
import {useInvestigation} from "./useInvestigation";
import {useLiveSource} from "./useLiveSource";
import {useMapCanvases} from "./useMapCanvases";
import {useSceneState} from "./useSceneState";
import {useSessionFiles} from "./useSessionFiles";
import {useShortcuts} from "./useShortcuts";
import {useUndo} from "./useUndo";

const Studio = lazy(() => import("../studio/Studio"));

export default function App() {
  const [run, setRun] = useState<RunInfo | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const t0 = performance.now();
    fetch("api/run?source_id=" + tabSource(), { cache: "no-store" }).then((r) => r.json()).then((r: RunInfo) => {
      checkSource(r);
      startDemo(r);
      timing.enable(r.timing);
      (window as unknown as { buildMs: number }).buildMs = performance.now() - t0;
      setRun(r);
    }).catch((e) => setError(String(e)));
  }, []);
  if (error) return <div className="error">{error}</div>;
  if (!run) return <div className="badge">Opening run…</div>;
  return <Explore key={run.source} run={run} replace={setRun} />;
}

export function Explore({ run: initial, replace }: { run: RunInfo; replace: (run: RunInfo) => void }) {
  const [browse, setBrowse] = useState(false);
  const [opened, setRun] = useState(initial);
  const storm=useTracking(opened);
  // A field relative to the storm is offered once a track gives a motion.
  const run=useMemo(()=>storm.moving?opened:{...opened,fields:opened.fields.filter(f=>!f.tracked)},[opened,storm.moving]);
  knownTracked(opened.fields);
  useEffect(()=>rememberDataset(run.path),[run.path]);
  useEffect(()=>keepSource(run.source),[run.source]);
  knownOff(run.user_off);
  useEffect(()=>{  // (your fields saved or deleted in a field browser: every list gets them)
    const changed=(e:Event)=>{
      const {fields,user_off}=(e as CustomEvent).detail;
      if(Array.isArray(fields)) setRun(r=>({...r,fields,user_off}));
    };
    window.addEventListener(FIELDS_EVENT,changed);
    return ()=>window.removeEventListener(FIELDS_EVENT,changed);
  },[]);
  const [refreshing, setRefreshing] = useState(false);
  const nt = run.times.length;
  const [base, setQ] = useState<MapQuery>(() => initialQuery(run));
  const [solo,setSolo]=useState<number>();
  const [groups,setGroups]=useState<LayerGroup[]>(loadGroups);
  const keepGroups=(next:LayerGroup[])=>{setGroups(next);try{saveGroups(next);}catch(e){setNotice("Could not save layer groups: "+e);}};
  const [shown, setShown] = useState<MapQuery | null>(null);
  const [shownLabel, setShownLabel] = useState<string>(); // the dataset's label for the drawn time
  useEffect(()=>{  // (its track deleted, or cleared by a refresh)
    if(!storm.moving && opened.fields.some(f=>f.tracked && f.name===base.fill)) setQ(p=>({...p,fill:opened.fill}));
  },[storm.moving,opened,base.fill]);
  const primaryIndex=base.primaryStorm??storm.index;
  const primaryTrack=storm.storms[primaryIndex]?.current??storm.current;
  const motion=usesMotion(base)?primaryTrack[base.t]?.motion:undefined;
  const investigation=useInvestigation();
  const {sectionOwner,sectionView,dockedLegends,separateLegends,anchors,soundings,soundingOptions,region,regionGroup,
    labels,parcelIds,parcelField,streamSelection}=investigation.state;
  const {setSectionOwner,setSectionView,setAnchors,setSoundings,saveSoundingOptions,
    setRegion,setRegionGroup,setLabels,setParcelIds,setParcelField,setStreamSelection}=investigation;
  const [stormRadius,setStormRadius]=useState<number>(); // (km: the regional plots follow the active storm)
  const probabilityBox=base.ensemble?.stat==="prob" && base.ensemble.spatial==="region" ? region??run.extent : undefined;
  // A section difference against the comparison run lapses when that comparison ends.
  const minus=base.sectionStyle?.minus;
  const lapsed=minus?.source!==undefined && minus.source!==base.comparison?.run.source;
  const sectionStyle=useMemo(()=>lapsed?{...base.sectionStyle,minus:undefined}:base.sectionStyle,[base.sectionStyle,lapsed]);
  const q=useMemo<MapQuery>(()=>({...base,motion,sectionStyle,ensemble:base.ensemble && {...base.ensemble,box:probabilityBox}}),
    [base,motion,probabilityBox,storm.storms,storm.index,storm.following,sectionStyle]);
  const triptych=!!q.comparison?.triptych;
  const count=1+panels(q).length, arranged=!triptych;
  const [prefs,setPrefs]=useState<Prefs>(loadPrefs);
  const keepPrefs=(change:Partial<Prefs>)=>setPrefs(p=>{
    const next={...p,...change};
    try{savePrefs(next);}catch{/* (private browsing: preferences last this visit) */}
    return next;
  });
  // A default arrangement saved in Preferences, used when its map count matches.
  const [ws,setWs]=useState(()=>prefs.layout && validLayout(prefs.layout,count) ?
    loadLayout(workspace(count),prefs.layout) : workspace(count));
  if(ws.ids.length!==count) setWs(fitPanels(ws,count));
  // The 3D view is open exactly while the query requests a scene (openScene makes room for it).
  const sceneTile=tileOf(ws,"scene");
  if(q.scene && !sceneTile && total(ws)<MAX_PANELS) setWs(addTile(ws,"scene"));
  else if(!q.scene && sceneTile) setWs(removeTile(ws,sceneTile.id));
  const selected=Math.max(0,ws.ids.indexOf(ws.selected));
  const maximized=arranged ? ws.full : undefined; // (a map or view id)
  // Nested arrangement: every view is a flat sibling placed by its rectangle (a split never
  // re-parents a map's canvas); dividers are drawn over them.
  const layoutTree=arrangement(ws), placed=placeViews(layoutTree);
  const views=arranged?total(ws):count; // maps and tiles on the grid
  // Rearranging must not reorder A/B/difference comparisons.
  const rearrangeable=arranged && views>1 && !ws.full && !q.comparison;
  const rearrange=(from:string,target:string,d:Drop)=>setWs(w=>d==="swap"?swap(w,from,target):moveView(w,from,target,d));
  const [hosts,setHosts]=useState<Partial<Record<TileKind,HTMLElement|null>>>({});
  // Stable callbacks: a new ref function each render would detach and reattach the host.
  const hostRef=useMemo(()=>Object.fromEntries(TILE_KINDS.map(kind=>[kind,(el:HTMLElement|null)=>
    setHosts(h=>h[kind]===el?h:{...h,[kind]:el})])) as Record<TileKind,(el:HTMLElement|null)=>void>,[]);
  const host=(kind:TileKind)=>arranged && tileOf(ws,kind) ? hosts[kind] ?? undefined : undefined;
  const tracks=[primaryTrack,...panels(q).map(p=>storm.storms[p.storm??storm.index]?.current??storm.current)];
  const owner=q.relative?.panel??Math.max(0,ws.ids.indexOf(sectionOwner));
  const sectionTime=sectionOutput(q,owner,nt);
  const line=sectionTime===undefined?undefined:relativeLine({...q,t:sectionTime},tracks[owner]??storm.current,run.extent);
  const sceneVisible=q.scene && needsView(ws,sceneTile?.id);
  const sceneState=useSceneState(q,sceneTile?.id,run.source);
  const {deferredCamera,sceneFrame,sceneStorm,surface,sceneCanvas,scene}=sceneState;
  const extraSections=useRef<Cut[]>([]);
  const [planes,setPlanes]=useState(true);
  const sectionData=useRef<MapResult["data"]|undefined>(undefined);
  const frames=run.storm_winds?[...run.wind_frames!,"storm"]:run.wind_frames;
  const parcels=useParcels(run,q,shown,setQ);
  const [dropAt,setDropAt]=useState<DropAt>(); // (a view dragged over another view)
  useEffect(()=>{
    if(!q.scene || !q.parcels) {setParcelIds([]);setParcelField("w");}
    if(!q.scene || !q.stream) setStreamSelection({pins:[],field:"_speed"});
  },[q.scene,!!q.parcels,!!q.stream]);
  const [retry, setRetry] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(prefs.speed);
  const onSurface = useRef<(() => void) | undefined>(undefined);
  const resume = useRef(false); // playback was running when an output failed
  const requested = useRef(0); // when the current query was sent
  useEffect(() => {
    const pause = () => { if (document.hidden) setPlaying(false); };
    document.addEventListener("visibilitychange", pause);
    return () => document.removeEventListener("visibilitychange", pause);
  }, []);
  const side=useRef<HTMLElement>(null);
  useEffect(()=>{
    const el=side.current!;
    const observer=new ResizeObserver(()=>{
      el.parentElement?.style.setProperty("--inspector-width",el.offsetWidth+"px");
    });
    observer.observe(el);
    return ()=>observer.disconnect();
  },[]);
  const [pinned,pin]=useState(prefs.pinned);
  const [left,dock]=useState(prefs.side==="left");
  const [clean,hide]=useState(false);
  const [layout,resetLayout]=useState(0);
  const [tool,selectTool]=useState(prefs.section);
  const [mapTab,setMapTab]=useState("fill"), [sceneTab,setSceneTab]=useState("surfaces"), [crossTab,setCrossTab]=useState("fill"); // (each view's open tab)
  function reveal(selector:string){
    if(selector!==tool){
      setSampling(false);parcels.arm(undefined);parcels.play(0);setDrawing(null);
    }
    selectTool(selector);
    if(run.tools.some(t=>t.click && packageCard(t.key)===selector)) {setMeasure(null);setSampling("tool");}
    hide(false);
    setInspector(true);
    requestAnimationFrame(()=>{
      const el=side.current?.querySelector<HTMLElement>(selector);
      if(!el)return;
      if(el instanceof HTMLDetailsElement)el.open=true;
      side.current!.scrollTop=0;
      el.querySelector("summary")?.focus({preventScroll:true});
    });
  }
  const [inspector, setInspector] = useState(true);
  const [end, setEnd] = useState(prefs.end);
  const [follow, setFollow] = useState(()=>params.has("follow")); // (a live source's run, once)
  useEffect(()=>{params.delete("follow");},[]);
  const [stage, setStage] = useState("");
  const [notice, setNotice] = useState("");
  const rev = useRef(0);

  const [hover]=useState(()=>new HoverStore()), setHover=hover.set; // (no render of the app per pointer move)
  const {offline,interval,setIntervalSeconds,checked,available,refresh,openDataset}=useLiveSource({
    run,q,shown,setQ,setRun,replace,nt,every:prefs.interval,rev,onSurface,setStage,refreshing,setRefreshing,browse,follow,playing,
    end,storm,setNotice,setHover,stopPan:()=>clearTimeout(settle.current)});

  useEffect(() => {
    if (!playing || refreshing) return;
    const next = playStep(q, shown, nt, end);
    if (next === "wait") return;
    if (next === "stop") { setPlaying(false); return; }
    // Give even a cached step a paint opportunity before advancing.
    let id:number;
    const frame=requestAnimationFrame(()=>{
      id=window.setTimeout(()=>setQ(p=>({...p,t:next})),playDelay(speed,performance.now()-requested.current));
    });
    return ()=>{cancelAnimationFrame(frame);clearTimeout(id);};
  }, [playing, shown, q, nt, end, refreshing, speed]);
  const [err, setErr] = useState("");
  const plotsState=useState<Chart[]>([]);
  const [plotsKey,resetPlots]=useState(0);
  const [draft,setDraft]=useState<{label:MapLabel;t:number}>();
  const soundingTime=shown?.t??q.t;
  const liveTime=anchors.some(p=>p.mode)?soundingTime:0;
  const samples=useMemo(()=>anchors.map(p=>sampleAt(p,liveTime,storm.current,run.extent)),
    [anchors,liveTime,storm.current,run.extent]);
  function changeMode(i:number,mode?:Sample["mode"]) {
    const point=samples[i].gap?anchors[i]:samples[i];
    setAnchors(anchors.map((p,j)=>i===j?{...point,mode}:p));
  }
  function pinSample(i:number) {
    if(samples.length<4 && !samples[i].gap) setAnchors([...anchors,{...samples[i],mode:undefined}]);
  }
  function domainMean() {
    const [a,b,c,d]=run.extent;
    setAnchors([...anchors,{x:(a+b)/2,y:(c+d)/2,t:soundingTime,box:run.extent,mode:"live"}]);
    setSampling(false);
  }
  const [soundingsKey,resetSoundings]=useState(0); // (undo reopens the panel with its earlier options)
  const pointing=usePointing();
  const {sampling,setSampling,toolPoint,seeding,setSeeding,drawing,setDrawing,measure,setMeasure,addingSection,preview,ghost,
    sampleStart}=pointing;
  const settledTime=!playing && !follow && !refreshing && shown?.t===q.t ? q.t : undefined;
  const sampleTime=soundings ? settledTime : undefined;
  const lastTime=useRef(q.t);
  const direction=useRef(1);
  const sampledHere=samples.some(p=>p.t===sampleTime);
  const readDirection=settledTime!==undefined && settledTime!==lastTime.current
    ? Math.sign(settledTime-lastTime.current) : direction.current;
  useEffect(()=>{
    if(settledTime===undefined) return;
    direction.current=readDirection;
    lastTime.current=settledTime;
  },[settledTime,readDirection]);
  // As v2: read ahead in the direction of the last step.
  const ahead=(t:number|undefined)=>t===undefined || t+readDirection<0 || t+readDirection>=run.times.length ? undefined : t+readDirection;
  usePreload(run.source,sampleTime,false,180);
  usePreload(run.source,sampledHere?ahead(sampleTime):undefined,true,600);
  // A section samples its own 3D field: an open section keeps it; a new one prefers the
  // plain 3D fill, else the field chosen while drawing. Load it when armed, then read ahead.
  const [sectionChoice,setSectionChoice]=useState<string>();
  const currentMap=panelQuery(q,selected);
  const fill3d=!currentMap.analysis && !q.ensemble && !q.comparison &&
    run.fields.some(f=>f.name===currentMap.fill && f.ndim===3) ? currentMap.fill : undefined;
  const chosen=run.fields.some(f=>f.name===sectionChoice && f.ndim===3) ? sectionChoice : undefined;
  const sectionField=hasVolumes(run) ? (q.line ? q.section : chosen ?? fill3d) : undefined;
  usePreload(run.source,drawing && !seeding && sectionField ? settledTime : undefined,false,180,sectionField);
  const sectionReads=shown?.line && shown.section ? [...new Set([shown.section,
    ...(shown.sectionStyle?.fills??[]).map(f=>f.field),...(shown.sectionStyle?.contours??[]).map(c=>c.field)])].join(",") : undefined;
  const volumeReads=sceneVisible ? sceneFields(q) : undefined;
  const sectionNext=sectionReads && settledTime!==undefined && panels(q)[owner-1]?.hold===undefined
    ? ahead(sectionTime) : undefined;
  const sceneNext=volumeReads ? ahead(settledTime) : undefined;
  const shared=sceneNext!==undefined && sceneNext===sectionNext;
  const fields=shared ? [...new Set((volumeReads+","+sectionReads).split(","))].join(",") : volumeReads;
  usePreload(run.source,shared ? undefined : sectionNext,true,600,sectionReads,sectionReads ? sectionTime : undefined);
  usePreload(run.source,sceneNext,true,600,fields,sceneVisible ? q.t : undefined);
  useEffect(()=>{  // (a field redefined: draw again, so no map or prefetch keeps the old definition)
    const again=()=>setRetry(n=>n+1);
    window.addEventListener(FIELDS_EVENT,again);
    return ()=>window.removeEventListener(FIELDS_EVENT,again);
  },[]);
  const restoring = useRef<ReturnType<typeof restore> | null>(null);

  const canvases=useMapCanvases({initial,run,q,triptych,setHover,setRetry,setErr});
  const {canvasRef,boxRef,map,linkedCanvases,linkedMaps,framing,settle,displayed,drawnQueries,full,reshape,paneWindow,
    grid,viewRevision,setViewRevision,moves,geo,place,redraw,drawSoon}=canvases;
  const {manualFrame,separateMaps,waiting,lastMap,clearFrames}=useFrames({
    run,q,base,shown,setShown,setShownLabel,prefs,ws,owner,maximized,nt,end,retry,refreshing,follow,playing,setPlaying,speed,
    solo,setSolo,err,setErr,setStage,setHover,triptych,tracks,primaryTrack,primaryIndex,storm,line,sectionTime,sceneVisible,
    volumeReads,canvases,sceneState,sectionData,extraSections,restoring,rev,requested,resume,onSurface,
    dragging:()=>!!drag.current});

  const [hiddenParcels,hideParcels]=useState<string[]>([]);
  const parcelFrame=(index:number)=>{
    const data=(index?linkedMaps.current[index-1]:map.current)?.data;
    if(!data || data.panel_folder || hiddenParcels.includes(ws.ids[index]) ||
       (index && (triptych || shown?.comparison?.triptych || panels(q)[index-1]?.folder))) return;
    return parcels.frameAt(data.t);
  };
  useLayoutEffect(()=>{
    [map.current,...linkedMaps.current].forEach((canvas,index)=>{
      if(!canvas) return;
      const geometry=parcelFrame(index)?.geometry;
      if(canvas.parcels===geometry) return;
      canvas.parcels=geometry;
      canvas.drawOverlays();
    });
  },[parcels.frameAt,hiddenParcels,ws.ids,viewRevision,triptych,q]);
  useEffect(()=>{
    if(sceneVisible && sceneFrame===shown)
      scene.current?.parcels(parcels.geometry && highlightParcels(parcels.geometry,parcelIds));
  },[parcels.geometry,shown,sceneVisible,sceneFrame,parcelIds]);

  const step = (dt: number) => {
    parcels.play(0);
    setQ((p) => ({ ...p, t: Math.min(Math.max(p.t + dt, 0), nt - 1) }));
  };
  const play = () => { if(playing || playable(q.t,nt,end,!!err)) {setFollow(false); setPlaying(!playing);} };
  const level = (dk: number, index: number) => setQ((p) => {
    if(index && p.comparison?.triptych)
      return {...p,fk:stepLevel(p.fk,dk,run)};
    if (index) {
      const item = panels(p)[index - 1];
      if(active==="contour" && item?.layers?.contour)
        return changePanel(p,index,{...item,layers:{...item.layers,ck:stepLevel(item.layers.ck,dk,run)}});
      if (!item || run.fields.find(f => f.name === item.field)?.ndim === 2) return p;
      return changePanel(p, index, { ...item, k: stepLevel(item.k, dk, run) });
    }
    const key = active === "fill" || !p.contour ? "fk" : "ck";
    if (key === "fk" && !p.analysis?.expr && run.fields.find(f => f.name === p.fill)?.ndim === 2) return p; // (a column field has no level)
    return { ...p, [key]: stepLevel(p[key], dk, run) };
  });

  const onKey = (e: React.KeyboardEvent) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === "Escape") { setMeasure(null); parcels.play(0); setSampling(false); parcels.arm(undefined); cancelDrag(); setDrawing(null); setHover(null); setPlaying(false); }
    const index = Number(e.currentTarget.getAttribute("data-panel"));
    const k = { ArrowLeft: () => step(-1), ArrowRight: () => step(1),
                " ": () => { if (!e.repeat) play(); }, Home: () => step(-nt), End: () => step(nt),
                ArrowUp: () => level(1, index), ArrowDown: () => level(-1, index) }[e.key];
    if (k) { e.preventDefault(); k(); }
    const f = zoomKey(e);
    if (f !== undefined) { e.preventDefault(); navigate(f, false, index); }
  };
  const inspect = () => { setMeasure(null); setSampling(false); parcels.arm(undefined); cancelDrag(); setDrawing(null); setPlaying(false); parcels.play(0); };

  const pending = shown !== q && (!err || waiting.length>0);
  // A failed time step, as opposed to a failed edit at the time already on screen.
  const timeFailed = !!err && run.time_labels[q.t] !== shownLabel;
  const skip = () => {
    setNotice("Skipped " + run.time_labels[q.t] + ": it failed to load");
    step(1);
    if (resume.current) setPlaying(true);
  };
  const levelLabel = (k: LevelValue) => levelText(k, run.z);
  const contours = useMemo(() => run.fields.filter(f => f.ndim === 3), [run.fields]);
  const primaryFill={field:q.fill,k:q.fk,bounds:q.bounds,cmap:q.cmap,log:q.log};
  const sharedFill={...primaryFill,bounds:q.comparison?.shared,cmap:q.comparison?.colors,log:undefined};
  const items:Panel[]=triptych?[sharedFill,sharedFill,primaryFill]:[primaryFill,...panels(q)];
  const labelGroups=items.map(p=>p.selectionGroup??"A").join("");
  useEffect(()=>{
    [map.current,...linkedMaps.current].forEach((canvas,i)=>{
      if(!canvas || (!canvas.labels.length && !labels.length)) return;
      canvas.labels=labels.filter(p=>labelGroups.length===1 || (p.group??"A")===labelGroups[i]);
      canvas.drawOverlays();
    });
  },[labels,labelGroups,full,q.mode,triptych]);
  const updateMap=(next:MapQuery)=>setQ(updatePanel(q,selected,next));
  const contourLines=contourList(currentMap);
  const setContours=(list:Contour[])=>setQ(setMapContours(q,selected,list));
  const [sectionDraft,setSectionDraft]=useState(false); // (section edits waiting for Apply, which a copy would drop)
  const alsoShow=(from:Target,layer:Copied)=>triptych?null:<AlsoShow key={"also"+from} q={q} from={from} layer={layer} apply={setQ}
    run={run} frames={frames??[]} sectionDraft={sectionDraft}/>;
  const selectedCanvas=selected?linkedMaps.current[selected-1]:map.current;
  const itemAt = (i:number) => i>=4 ? currentMap.overlays![i-4] : items[i];
  const layer = (i: number) => i>=4 ? selectedCanvas?.data?.layers.filter(l=>l.kind==="fill")[
    1+(currentMap.overlays?.slice(0,i-4).filter(o=>!o.hidden).length??0)] : (i ? linkedMaps.current[i-1] : map.current)?.fill();
  useEffect(()=>{
    if(solo===undefined) return;
    selectedCanvas?.colourFills(layer(solo));selectedCanvas?.draw();
    return ()=>{selectedCanvas?.colourFills();selectedCanvas?.draw();};
  },[solo,selectedCanvas]);
  useEffect(()=>{setSolo(undefined);},[selected]);
  function soloButton(i:number){
    if(!currentMap.overlays?.length)return null;
    return <button disabled={shown!==q} aria-pressed={solo===i} onClick={()=>{
      const next=solo===i?undefined:i;
      setPlaying(false);setFollow(false);

      setSolo(next);
    }}>{solo===i?"Show all fills":"Solo fill"}</button>;
  }
  const stopPlayback = () => { setPlaying(false); setFollow(false); };
  function lead(index:number) {
    const next=makeLeader(q,ws,index,nt);
    if(typeof next==="string") {setNotice(next);return;}
    const item=panels(q)[index-1], view=linkedMaps.current[index-1]?.view;
    if(view && (item.view || item.offset || !framing.current))
      next.q.view=[view.x0,view.x1,view.y0,view.y1];
    clearTimeout(settle.current);
    commitOwn.current.forEach(timer=>clearTimeout(timer));
    inspect();setSolo(undefined);setHover(null);setFollow(false);
    if(item.offset && !item.view) storm.follow(true);
    // Apply the new viewport and all linked frames together, without a second storm shift.
    restoring.current={query:next.q};
    setWs(next.w);
    setQ(next.q);
    setNotice("Map "+(index+1)+" is now Map 1 and leads playback and shared navigation.");
  }
  const links = mapLinks(items, i=>shown===q && !triptych ? layer(i) : undefined);
  const linkSummary = (index:number) => summary(links,String(index),id=>"map "+(Number(id)+1));
  const setScale = (i:number, change:{bounds?:Bounds;cmap?:string;log?:true}) => {
    if(i>=4) updateMap(changePanel(currentMap,i,{...itemAt(i),...change}));
    else setQ([i,...partners(links,"style",String(i)).map(Number)].reduce((next,j)=>changePanel(next,j,{...items[j],...change}),q));
  };
  const scaleControls = (i: number) => <Scale key={i} layer={shown===q?layer(i):undefined} bounds={itemAt(i).bounds} cmap={itemAt(i).cmap} log={triptych && i<2?undefined:!!itemAt(i).log}
    linked={i>=4?[]:partners(links,"style",String(i)).map(Number)} start={stopPlayback} apply={change=>setScale(i,change)}/>;
  const flat = !currentMap.analysis?.expr && run.fields.find((f) => f.name === currentMap.fill)?.ndim === 2; // (e.g. composite reflectivity)
  const shownLine=displayed.current.line;
  const displayedSection=sectionData.current??map.current?.data;
  const additional=extraSections.current;
  useEffect(()=>{
    if(!sceneVisible || !scene.current) return;
    const ready=planes && !manualFrame && sceneFrame===shown && shownLine && displayedSection?.section && displayedSection.t===sceneFrame?.t;
    scene.current.sections(ready?[{line:shownLine,data:displayedSection},...additional]:[]);
  },[planes,manualFrame,sceneVisible,sceneFrame,shown,shownLine,displayedSection,additional]);
  useEffect(()=>{
    if(!sceneVisible) return;
    const mark=()=>{
      const at=hover.get();
      scene.current?.cursor(sceneFrame===shown && !at?.in3D?at:null); // (over 3D the pointer itself shows the place)
    };
    mark();
    return hover.subscribe(mark);
  },[sceneVisible,sceneFrame,shown,hover]);
  // On the maps: the line as last placed, at the drawn time, so a dragged end stays put while its section loads.
  const markedLine=shownLine && (relativeLine({...q,t:sectionOutput(shown??q,owner,nt)??-1},displayed.current.tracks[owner]??{},run.extent)??shownLine);
  const comparison = q.comparison;
  const ens = q.ensemble;
  // The inspector card shown: a tool this dataset or mode does not offer falls back to the layers.
  const tools=[run.z&&!comparison&&!ens&&".analysis",run.track_metrics&&".tracking",run.capabilities.grid&&".regional",
    run.native_parcels&&".parcels",run.capabilities.pdecomp!==undefined&&".pressure",...run.tools.map(t=>packageCard(t.key))]
    .filter((card):card is string=>typeof card==="string");
  const focused=shownCard(tool,tools,[...q.scene?[SCENE]:[],...q.line?[CROSS]:[]]);
  const packageTool=run.tools.find(t=>packageCard(t.key)===focused);
  const toolShown=!!packageTool && inspector && !clean;
  useEffect(()=>{if(!toolShown) setSampling(s=>s==="tool"?false:s);},[toolShown]); // (its card closed: clicks are the map's again)
  const linkTab=selected>0 ? !!panels(q)[selected-1] : q.mode==="linked" && !!run.track_metrics;
  const mapParts=[
    {key:"fill",label:"Fill",note:currentMap.overlays?.length && currentMap.overlays.length+1},
    ...contours.length?[{key:"contours",label:"Contours",note:contourLines.length}]:[],
    ...run.wind_frames?.length?[{key:"wind",label:"Vectors",note:windList(currentMap).length}]:[],
    ...linkTab?[{key:"links",label:"Links"}]:[],
  ];
  const mapPart=shownPart(mapTab,mapParts);
  const onMap=focused!==SCENE && focused!==CROSS; // (the selected map, not another view, is being edited)
  const tabs=focused===SCENE ? {parts:sceneParts(q),part:sceneTab,setPart:setSceneTab} :
    focused===CROSS ? {parts:sectionParts(q.sectionStyle),part:crossTab,setPart:setCrossTab} :
    {parts:mapParts,part:mapPart,setPart:setMapTab};
  // The up and down keys step the first contour's level while its tab is open, else the fill's.
  const active=inspector && !clean && focused===LAYERS && mapPart==="contours" ? "contour" : "fill";
  const selectMap=(id:string)=>{setWs(w=>({...w,selected:id,full:w.full && id}));reveal(LAYERS);};
  const viewButtons=[
    ...(arranged?ws.ids:[ws.ids[selected]]).map(id=>({key:id,label:"Map "+(ws.ids.indexOf(id)+1),
      on:focused===LAYERS && id===ws.ids[selected],choose:()=>selectMap(id)})),
    ...q.line?[{key:"section",label:TILE_NAMES.section,on:focused===CROSS,choose:()=>editSection()}]:[],
    ...q.scene?[{key:"scene",label:"3D",on:focused===SCENE,choose:()=>{focusTile("scene");reveal(SCENE);}}]:[],
  ];
  useEffect(()=>keepPrefs({section:tool}),[tool]); // (the open section, per browser)
  const decisions = shown===q ? map.current?.fill()?.decisions : undefined;
  function updateEnsemble(change:Partial<NonNullable<MapQuery["ensemble"]>>) {
    if (ens) setQ({...q,bounds:undefined,ensemble:{...ens,...change}});
  }
  function applyAlignment(alignment?:string,trackSummary?:string[]) {
    setQ(prev=>ens && prev.ensemble?.id===ens.id?
      {...prev,bounds:undefined,ensemble:{...prev.ensemble,alignment,trackSummary}}:prev);
  }
  const frame=manualFrame??shown;
  /** Before the whole query is replaced: nothing half placed or half drawn, and no window still to be asked for. */
  function endEdits() {
    clearTimeout(settle.current);
    commitOwn.current.forEach(timer=>clearTimeout(timer));
    inspect();setSolo(undefined);setHover(null);
  }
  const {resumable,setResumable,saveExplore,saveReusable,loadExplore}=useSessionFiles({
    run:opened,q,shown,ws,setWs,setQ,views,count,storm,parcels,investigation,plotsState,refreshing,setRefreshing,map,scene,
    deferredCamera,restoring,endEdits,stopPlayback,setNotice,setDraft,setSampling,setDrawing,hideParcels,resetPlots,
    forget:()=>forgetSteps()});

  const {can,travel,forgetSteps}=useUndo({
    base,q,shown,ws,setWs,setQ,run,playing,refreshing,err,storm,parcels,investigation,canvases,sceneState,sceneTile,
    restoring,windowNow:()=>windowNow(),endEdits:()=>{endEdits();setFollow(false);},setNotice,resetSoundings});
  const [help,openHelp]=useState(false);
  const [studio,setStudio]=useState(false);
  const [sent,setSent]=useState(0); // (a view was refused: the figure may have changed)
  const showStudio=()=>{setPlaying(false);setStudio(true);};
  function showPlace({card,tab,heading}:Place) {
    if(tab) (card===SCENE?setSceneTab:card===CROSS?setCrossTab:setMapTab)(tab);
    reveal(card);
    if(heading) requestAnimationFrame(()=>{
      const summary=[...side.current?.querySelectorAll("summary")??[]].find(s=>s.textContent?.startsWith(heading));
      if(!summary) return;
      (summary.parentElement as HTMLDetailsElement).open=true;
      summary.scrollIntoView({block:"nearest"});
      summary.focus({preventScroll:true});
    });
  }

  const mapName="Map "+(selected+1);
  const targets=[...Array.from({length:triptych?3:count},(_,i)=>"Map "+(i+1)),
    ...q.scene?["3D"]:[],...q.line?["Section"]:[],...soundings?["Soundings"]:[],
    ...host("series")||plotsState[0].length?["Series"]:[],...q.parcels && !parcels.preview?["Parcels"]:[]];
  const [requestedView,setTarget]=useState("");
  const target=targets.includes(requestedView)?requestedView:mapName;
  useEffect(()=>{
    if(focused===LAYERS) setTarget(mapName);
    if(focused===SCENE) setTarget("3D");
    if(focused===CROSS) setTarget("Section");
  },[focused,mapName]);
  const navigation=useMapNavigation({
    q, setQ, run, shown, triptych, selected, links, geo, map, linkedMaps, framing, settle, full, paneWindow,
    place, drawSoon, setHover, setViewRevision, previewBox:pointing.previewBox });
  const {drag,commitOwn,hoverPanel,panelGroup,onMove,windowNow,navigate}=navigation;
  useShortcuts({travel,inspect,openHelp,hide,clean,step,nt,play,level,selected,navigate});
  const {
    exportIndex, reference, setReference, visibleReference, showReference, imageDisabled, capture,
    figureReason, figureDisabled, stormAt, sendView, sceneNow, toFigures, saveFigure, exporting, exportEnsemble,
    pairTitle, exportMap } = useExports({
    run, q, shown, shownLabel, refreshing, solo, triptych, selected, target, owner, map, linkedMaps,
    canvasRef, linkedCanvases, scene, sceneCanvas, sceneFrame, sectionTime, displayedSection, markedLine,
    storm, parcels, parcelFrame, samples, soundingOptions, charts: plotsState[0], layer, levelLabel,
    setNotice, showStudio, setSent });
  const {selecting,cancelDrag,dragBox,pointerDown,pointerUp}=mapPointer({
    pointing,navigation,canvases,investigation,run,q,setQ,shown,nt,ws,setWs,arranged,views,items,triptych,onMap,storm,parcels,
    samples,sectionField,setNotice,setHover,setDraft,selectTool,reveal,openView,openScene,
    showSoundings});
  const stormFix=stormRadius && shown ? storm.current[shown.t] : undefined;
  const boxes:{group?:Sample["group"];box:Sample["box"];color:string;round?:boolean;outline?:boolean}[]=[...samples.map((sample,i)=>({group:sample.group,box:soundings && !sample.gap?sample.box:undefined,color:["#38bdf8","#f472b6","#a3e635","#fbbf24"][i]})),
    {box:sampling==="scene"?preview:q.scene?q.sceneBox:undefined,color:"#71e3ec",outline:sampling!=="scene"},
    {group:sampleStart.current?.group,box:sampling===true?preview:undefined,color:"#0891b2"},
    {group:sampling==="region" && preview?sampleStart.current?.group:regionGroup,color:"#aa4600",round:!!stormFix && sampling!=="region",
      box:sampling==="region"?preview??region:stormFix?[stormFix.x-stormRadius!,stormFix.x+stormRadius!,stormFix.y-stormRadius!,stormFix.y+stormRadius!]:stormRadius?undefined:region},
    {box:!sampling && preview ? preview : q.scene?q.stream?.box:undefined,color:"#005965"}];
  /** The section, soundings, plots or 3D in a panel of its own beside map `id`, along its longer side;
   * with four views open it stays where the tool puts it without one. */
  function openView(kind:TileKind,id=ws.selected,side?:"right"|"bottom") {
    if(!arranged) return;
    const r=placed.rects[id], box=panelGroup.current;
    const to=side ?? (r && box && r.h*box.clientHeight>r.w*box.clientWidth ? "bottom" : "right");
    setWs(w=>addTile({...w,selected:id},kind,to));
  }
  const closeView=(kind:TileKind)=>setWs(w=>{const tile=tileOf(w,kind); return tile?removeTile(w,tile.id):w;});
  function showSoundings(on:boolean) {
    setSoundings(on);
    if(on) openView("sounding"); else closeView("sounding");
  }
  function openScene(sceneBox?:RunInfo["extent"]) {
    if(sceneBox && run.xh && run.yh) {
      const [a,b,c,d]=sceneBox;
      if(nearest(run.xh,a)===nearest(run.xh,b) || nearest(run.yh,c)===nearest(run.yh,d)) {
        setNotice("Drag a larger box spanning at least two grid points on each axis.");
        return;
      }
    }
    if(!q.scene && total(ws)>=MAX_PANELS) {
      setSampling(false);
      setNotice("Four views at most. Close a view to open 3D.");
      return;
    }
    setNotice("");setSampling(false);selectTool(SCENE);
    if(!q.scene) openView("scene");
    setQ({...q,scene:true,sceneBox,comparison:q.comparison && {...q.comparison,triptych:false},
      ...(!q.surfaces && sceneDefaults(run))});
  }
  // Before map `linked` goes: a new leader brings its window; the section and dialogs move on.
  function leaveMap(linked:number) {
    if(!linked && panels(q)[0]?.offset && linkedMaps.current[0]?.data && map.current) {
      framing.current=null;
      map.current.view=reshape(linkedMaps.current[0].view);
    }
    if(owner===linked) setSectionOwner(ws.ids[linked===0?1:0]);
    setDrawing(null);
  }
  // A storm-following section whose map goes stays where it was drawn.
  const keepLine=(linked:number,next:MapQuery)=>
    q.relative?.panel===linked && displayed.current.line && shown===q ? {...next,line:displayed.current.line} : next;
  function setKind(id:string,kind:TileKind|"map") {
    const linked=ws.ids.indexOf(id);
    let next=changeView(q,ws,id,kind);
    if(next.w===ws) return;
    clearTimeout(settle.current);inspect();setNotice("");
    if(linked>=0) {leaveMap(linked);next={...next,q:keepLine(linked,next.q)};}
    setQ({...next.q,...(kind==="scene" && !q.surfaces && sceneDefaults(run))});setWs(next.w);
    if(kind==="map") selectTool(LAYERS);
    else if(kind==="scene") selectTool(SCENE);
    else if(kind==="section" && q.line) selectTool(CROSS);
  }
  function closeScene() {
    setSampling(false);
    setQ({...q,scene:undefined,sceneBox:undefined});
  }
  // The rail's 3D button: pick an area (or the whole domain), or close the 3D view.
  function toggleScene() {
    clearTimeout(settle.current);
    if(q.scene) { closeScene(); return; }
    if(sampling==="scene") { setSampling(false); return; }
    if(total(ws)>=MAX_PANELS) { setNotice("Four views at most. Close a view to open 3D."); return; }
    inspect();setFollow(false);setSampling("scene");
    if(!pinned) setInspector(false);
  }
  function toggleSampling() {
    setMeasure(null);setPlaying(false); setFollow(false); parcels.arm(undefined); setDrawing(null);
    setSampling(sampling!==true && samples.length<4);
    showSoundings(sampling!==true || samples.length>0);
    setTarget("Soundings");
  }
  const focusTile = (kind:TileKind) => {
    setTarget(targetOf(kind));
    hide(false);
    setWs(w=>w.full ? {...w,full:tileOf(w,kind)?.id} : w);
  };
  const removeSample = (i:number) => {
    setAnchors(anchors.filter((_,j)=>i!==j));
    if (samples.length===1) showSoundings(false);
  };
  const editSection = () => {focusTile("section");reveal(CROSS);};
  const closeSection = () => {
    setHover(null);
    setDrawing(null);
    setSectionChoice(undefined);setSectionView(defaultSectionView);
    closeView("section");
    setQ(p=>({...p,relative:undefined,line:undefined,cuts:undefined,section:undefined}));
  };
  const closeSoundings = () => {setSampling(false);showSoundings(false);};
  const trayItems=itemTray({run,q,investigation,samples,colors:boxes.map(b=>b.color),plotsState,parcels,reference,setReference,
    showReference,changeMode,pinSample,removeSample,inspect,showSoundings,focusTile,capture,setDraft,editSection,closeSection,
    closeScene,reveal,plotted:!!host("series"),setNotice,figureDisabled,saveFigure});
  const panel = (linked: number) => {
    const previewing=linked===selected && solo!==undefined;
    const legendIndex=previewing?solo:linked;
    // One colourbar for visible maps with the same scale: the first of them shows it.
    const sharing=!separateLegends && !previewing && legendIndex<4 && !(arranged && ws.full) ?
      Array.from({length:count},(_,i)=>i).filter(i=>(i!==selected||solo===undefined) && sameScale(layer(i),layer(legendIndex))) : [legendIndex];
    const liveView=()=>(linked?linkedMaps.current[linked-1]:map.current)?.view; // (as the map moves)
    const view=liveView();
    const track=displayed.current.tracks[linked]??{};
    const drawnTime=(linked?linkedMaps.current[linked-1]:map.current)?.data?.t??shown?.t??q.t;
    const motion=shown && track[drawnTime]?.motion;
    const panelState=layer(linked)?drawnQueries.current[linked]:undefined;
    const blocked=!linked && count>1?promotionError(q,nt):undefined;
    const drawnPanel=linked?linkedMaps.current[linked-1]?.data:undefined;
    const drawnFolder=drawnPanel?.panel_folder;
    const requestedFolder=linked?panels(q)[linked-1]?.folder:undefined;
    const showSelection=(group?:Sample["group"])=>items.length===1 || items[linked]?.selectionGroup===group;
    const comparisonOnly=!!(linked && shown?.comparison?.triptych);
    const section=comparisonOnly || (shown?.relative && shown.relative.panel!==linked)?undefined:markedLine;
    const id=ws.ids[linked], maximized=arranged && !!ws.full && ws.full===id;
    const parcelView=parcelFrame(linked);
    const movable=rearrangeable && selected===linked;
    const drop=dropTarget(id,rearrangeable,dropAt,setDropAt,(from,d)=>rearrange(from,id,d));
    return (
      <div className="pane" key={linked} ref={drop.ref} data-selected={arranged && (count>1 || !!q.scene || !!q.line) && selected===linked && onMap}
        data-right={maximized || (arranged ? (placed.rects[id]??FULL).x+(placed.rects[id]??FULL).w>99.99 : linked===2)}
        data-last={arranged?corner(placed.rects[id]):triptych && linked===2}
        data-full={maximized} style={!arranged?undefined:paneStyle(placed.rects[id]??FULL)}>
      {drop.hint}
      {arranged && <PaneHead {...{linked,id,q,setQ,ws,setWs,shown,refreshing,selected,count,views,maximized,movable,rearrangeable,blocked,
        onMap,selectTool,addable,openView,lead,leaveMap,keepLine,hiddenParcels,hideParcels}}
        parcelsHere={!!parcels.active && !requestedFolder && !drawnFolder} otherRun={!!requestedFolder} others={viewPlaces}
        move={rearrange} kindMenu={kindMenu}/>}
      <div className="map-body">
      <div className="map-frame">
      {selected===linked && <MapRail run={run} volumes={hasVolumes(run) && contours.length>0} analysis={!!run.z && !comparison && !ens}
        card={inspector?focused:undefined} inspecting={!drawing&&!sampling&&!parcels.pick&&!measure} measuring={!!measure}
        labelling={sampling==="label"} sectioning={!!drawing&&!seeding} picking={sampling===true}
        scene={!!q.scene} choosingScene={sampling==="scene"} canSample={!!shown} framing={framing.current}
        quick={!inspector && fillControls} navigate={navigate} reveal={reveal} toggleScene={toggleScene}
        pan={()=>{setMeasure(null);cancelDrag();setDrawing(null);setSampling(false);parcels.arm(undefined);boxRef.current?.focus();}}
        measure={()=>{cancelDrag();setDrawing(null);setSampling(false);parcels.arm(undefined);setMeasure(measure?null:[]);}}
        label={()=>{inspect();setSampling(sampling==="label"?false:"label");}}
        section={()=>{
          setMeasure(null);setSampling(false);parcels.arm(undefined);setPlaying(false);addingSection.current=false;setSeeding(false);setDrawing(drawing&&!seeding?null:[]);
        }}
        soundings={()=>{
          if(!pinned&&!soundings)setInspector(false);
          toggleSampling();
        }}/>}
      <div data-panel={linked} ref={linked ? undefined : boxRef} className="map" onPointerDownCapture={()=>setTarget("Map "+(linked+1))} tabIndex={0} onKeyDown={onKey}
        onPointerDown={e=>pointerDown(e,{linked,id,drawnTime,track,otherRun:!!(requestedFolder || drawnFolder)})}
        onLostPointerCapture={cancelDrag} onPointerCancel={cancelDrag}
        onDoubleClick={e=>{
          if(!drawing && !measure && !parcels.pick && !sampling &&
            !(e.target as Element).closest(".legend,.endpoint,.error")) navigate(0,false,linked);
        }}
        onPointerUp={e=>pointerUp(e,linked)}
        onPointerMove={e=>selecting ? dragBox(e) : onMove(e)}
        style={selecting?{touchAction:"none",userSelect:"none",cursor:"crosshair"}:undefined}
        onPointerLeave={() => setHover(null)}>
        <canvas ref={linked ? el => { linkedCanvases.current[linked - 1] = el; } : canvasRef} />
        {view && <Hovered store={hover}>{hover=><Follow moves={moves}>{()=><MapMarks view={liveView()??view} boxes={comparisonOnly?[]:boxes.filter(b=>!("group" in b) || showSelection(b.group))} measure={measure} hover={hover} section={section} extent={run.extent}
          moveSection={section && !selecting && !drawing && !measure && !parcels.pick && !requestedFolder && !drawnFolder ?
            to=>setQ(p=>moveLine(p,section,to)) : undefined}
          track={shown?track:undefined} drawnTime={drawnTime} ghost={track===storm.current?ghost:undefined}
          samples={comparisonOnly?[]:samples.map(p=>!p.gap && showSelection(p.group)?p:undefined)}
          crosshair={hover?.sectionMap===linked || partners(links,"cursor",String(hover?.sectionMap??hoverPanel.current)).includes(String(linked))}/>}</Follow>}</Hovered>}
        {view && section && !requestedFolder && !drawnFolder && additional.map(({line},i)=>
          <Follow key={i} moves={moves}>{()=><Transect names={ends(i+1)} view={liveView()??view} section={line} extent={run.extent}
            move={shown===q && !selecting && !drawing && !measure && !parcels.pick ? to=>{
              if(to[0]!==to[2] || to[1]!==to[3]) setQ(p=>({...p,cuts:p.cuts?.map((l,j)=>j===i?to:l)}));
            }:undefined}/>}</Follow>)}
        <MapBadge {...{linked,run,q,shown,shownLabel,triptych,nt,canvases,frame,layer,levelLabel,pending,err,separateMaps,waiting,stage,
          owner,sectionTime,sampling,storm,parcels,track,drawnTime,motion,panelState,drawnPanel,requestedFolder,comparisonOnly,
          parcelView,pairTitle}} section={!!section} solo={previewing?solo:undefined}/>
        {shown && sharing[0]===legendIndex && <Legend key={layout} docked={dockedLegends} scale={layer(legendIndex)}
          units={(layer(legendIndex)?.units??"")+(sharing.length>1?" · maps "+sharing.map(i=>i+1).join(", "):"")}
          edit={shown === q ? bounds=>setScale(legendIndex,{bounds}) : undefined} start={stopPlayback} />}
        {!linked && err && <div className="error">{err} <button onClick={() => setRetry((n) => n + 1)}>Retry</button>
          {timeFailed && q.t < nt - 1 && <button onClick={skip}>Skip to next output</button>}</div>}
      </div>
      </div>
      {linked===owner && <>
      {shownLine && map.current?.data && (s=>host("section")?createPortal(s,host("section")!):s)(
        <Section key={layout} placement={sectionView} place={setSectionView} unavailable={!!err} tiled={!!host("section")} line={shownLine} data={sectionData.current??map.current.data} locate={point=>setHover(point && {...point,sectionMap:linked})}
          cuts={additional} paths={displayedSection && parcelFrame(linked)?parcels.frameAt(displayedSection.t).geometry:undefined}
          planes={planes} togglePlanes={()=>setPlanes(p=>!p)} canEdit={shown===q && !playing}
          add={()=>{
            inspect();setSeeding(false);addingSection.current=true;setDrawing([]);
            if(ws.full) setWs(w=>({...w,full:undefined}));
            if(sectionView.position==="maximize") setSectionView(defaultSectionView);
          }}
          remove={i=>setQ(p=>i?{...p,cuts:p.cuts?.filter((_,j)=>j!==i-1)}:
            {...p,line:p.cuts?.[0],relative:undefined,cuts:p.cuts?.slice(1)})}
          mapCanvas={linked?linkedCanvases.current[linked-1]:canvasRef.current} view={()=>liveView()??map.current!.view} moves={moves} revision={viewRevision} hover={hover}
          maximized={!!ws.full && tileOf(ws,"section")?.id===ws.full}
          pin={arranged && views<MAX_PANELS && !tileOf(ws,"section")?()=>openView("section",id):undefined} unpin={()=>closeView("section")}
          fields={contours} field={q.section??""} choose={section=>setQ(p=>({...p,section}))}
          limits={shown===q?([low,high])=>setQ(p=>({...p,sectionStyle:{...p.sectionStyle,low,high}})):undefined} stopPlayback={stopPlayback}
          style={q.sectionStyle} selected={focused===CROSS} edit={editSection}
          select={()=>{if(sectionOf(focused)==="views") selectTool(CROSS);}}
          close={closeSection}/>)}
      </>}
      </div>
      </div>
    );
  };
  const offered=(kind:TileKind)=>kind==="sounding" ? !!run.capabilities.soundings : kind==="series" ? !!run.capabilities.grid : hasVolumes(run) && contours.length>0;
  const addable=TILE_KINDS.filter(kind=>kind!=="scene" && !tileOf(ws,kind) && offered(kind));
  const kindMenu=(id:string,kind:TileKind|"map",why?:string)=><KindMenu id={id} kind={kind} why={why} name={viewName(id)}
    ws={ws} offered={offered} setKind={setKind}/>;
  const soundingView=soundings && <Soundings focus={()=>setTarget("Soundings")} key={plotsKey+"."+soundingsKey} initial={soundingOptions} changed={saveSoundingOptions} track={storm.current} run={run} points={samples} picking={sampling===true}
        close={closeSoundings}
        remove={removeSample} mode={changeMode} pin={pinSample} domain={domainMean}
        pick={toggleSampling}/>;
  const viewName=(id:string)=>{const tile=ws.tiles.find(t=>t.id===id);
    return tile ? "the "+TILE_NAMES[tile.kind].toLowerCase()+" view" : "map "+(ws.ids.indexOf(id)+1);};
  const viewPlaces=()=>ws.order.map((o,s):[string,string]=>[o,`${viewName(o)} (${where(ws,views,s)})`]);
  const fillControls=<>
          <FieldPicker fields={run.fields} title="Fill" value={currentMap.fill}
            choose={field => field !== currentMap.fill && updateMap(changePanel(currentMap, 0, { field, k:currentMap.fk }))} />
          {!flat && <Level run={run} k={currentMap.fk} name="fill" set={fk=>updateMap({...currentMap,fk})}/>}
  </>;
  return (
    <div className={clean?"app clean":"app"}>
      <TopBar {...{run,q,setQ,shown,ws,setWs,nt,items,selected,triptych,tracks,line,refreshing,refresh,browse,setBrowse,openDataset,
        resumable,setResumable,loadExplore,canvases,side,focused,inspector,setInspector,clean,hide,dock,pin,resetLayout,reveal,
        selectTool,setMapTab,setSectionView,setSampling,setDrawing,setPlaying,setNotice,can,travel,openHelp,showStudio}}/>
      {studio && <Suspense fallback={null}><Studio t={q.t} close={()=>setStudio(false)} views={targets} resend={(name,to,rev)=>sendView(name,to,rev)} scene={sceneNow}
        times={run.times} storms={run.track_metrics?storm.storms.map((_,i)=>stormAt(i)):[]} storm={storm.index}/></Suspense>}
      {help && <Help cards={[LAYERS,".export-section",".settings-section",...tools,...q.scene?[SCENE]:[],...q.line?[CROSS]:[]]}
        tools={[LAYERS,".export-section",".settings-section",...tools]} show={showPlace} close={()=>openHelp(false)}/>}
      {draft && <Annotation {...draft} times={run.time_labels} close={()=>setDraft(undefined)} save={next=>{
        setLabels(labels.includes(draft.label)?labels.map(p=>p===draft.label?next:p):[...labels,next]);
        setDraft(undefined);
      }}/>}
      <div className="workspace" data-float={inspector&&!pinned&&!clean?(left?"left":"right"):undefined}>
      <aside ref={side} data-tool={focused.slice(1)} style={inspector?undefined:{display:"none"}}
        className={"bar inspector "+(pinned?"pinned":"floating")+(left?" left":"")} aria-label="Inspector">
        <InspectorHead shown={focused} toolName={TOOLS[focused] ?? packageTool?.label} choose={reveal} views={viewButtons} pinned={pinned} left={left}
          {...tabs}
          dock={()=>{resetPosition(side.current);dock(!left);}} pin={()=>{resetPosition(side.current);pin(!pinned);}}
          close={()=>setInspector(false)}/>
        <LayersCard {...{run,q,setQ,ws,selected,currentMap,updateMap,triptych,part:mapPart,linkTab,frames,contours,contourLines,setContours,
          alsoShow,canvases,storm,linkSummary,prefs,investigation,region,shown,refreshing,updateEnsemble,applyAlignment,
          decisions,exporting,exportEnsemble,scaleControls,soloButton,setSolo,setNotice,levelLabel,flat,reveal,side,
          groups,keepGroups}} fillControls={inspector&&focused!==".analysis"&&fillControls}/>
        {q.line && <SectionSettings key={JSON.stringify(q.sectionStyle)} part={crossTab} show={setCrossTab}
          fields={contours} field={q.section??""} choose={section=>setQ(p=>({...p,section}))}
          style={q.sectionStyle} apply={sectionStyle=>setQ(p=>({...p,sectionStyle}))}
          also={layer=>alsoShow("section",layer)} drafting={setSectionDraft}
          frames={[...run.wind_frames??[],...q.motion?["storm"]:[]]} labels={run.time_labels} t={sectionTime??q.t}
          comparison={comparison && {source:comparison.run.source,name:comparison.run.name}}/>}
        {q.scene && <SceneSettings part={sceneTab} q={q} setQ={setQ} run={run} frames={frames} fields={contours}
          inset={prefs.inset} setInset={inset=>keepPrefs({inset})} view={()=>scene.current} redrawArea={()=>{inspect();setSampling("scene");setInspector(false);}}
          seeding={seeding && !!drawing} stopDrawing={()=>setDrawing(null)} drawSeedBox={()=>{
            setSampling(false); parcels.arm(undefined); setPlaying(false); setFollow(false); setSeeding(true);
            setDrawing(seeding && drawing ? null : []);
          }}/>}
        {run.z && !comparison && !ens && <FillAnalysis key={ws.selected+JSON.stringify(currentMap.analysis)}
          controls={focused===".analysis"&&inspector?fillControls:null} run={run} t={selected?panelTime(items[selected],q.t,nt)??q.t:q.t} value={currentMap.analysis} apply={analysis=>{
            setPlaying(false);setFollow(false);updateMap({...currentMap,analysis,bounds:undefined,cmap:undefined,log:undefined});
          }}/>}
        {run.track_metrics && <Tracking run={run} t={shown?.t??q.t} p={storm}
          members={ens?{group:ens,apply:applyAlignment}:undefined}
          disabled={!shown||shown!==q||refreshing||playing||follow} picking={sampling==="track"}
          pick={()=>{setDrawing(null);parcels.arm(undefined);parcels.play(0);setSampling(sampling==="track"?false:"track");}}/>}
        {run.native_parcels && <Parcels p={parcels} stop={playing||follow||browse||!!err||!!drawing||!!sampling} disabled={!shown||shown!==q||refreshing}
          start={()=>{setSampling(false);setDrawing(null);setPlaying(false);setFollow(false);}}/>}
        {run.capabilities.grid && <Regional key={plotsKey} go={t=>{stopPlayback();parcels.play(0);setQ(p=>({...p,t}));}}
          start={{field:currentMap.fill,level:currentMap.fk}} radius={stormRadius} setRadius={setStormRadius}
          storm={run.track_metrics?{name:"Storm "+(storm.index+1),fixes:storm.current}:undefined} plotsState={plotsState} plotHost={host("series")} firstPlot={()=>openView("series")} comparison={comparison} run={run} ensemble={ens} filterMembers={ens?subset=>updateEnsemble({subset}):undefined} t={shown?.t??q.t}
          box={region} selectBox={box=>{setRegionGroup(items[selected]?.selectionGroup);setRegion(box);}} picking={sampling==="region"}
          clear={()=>{setRegion(undefined);if(sampling==="region") setSampling(false);}}
          pick={()=>{setDrawing(null);parcels.arm(undefined);setPlaying(false);setFollow(false);
            setSampling(sampling==="region"?false:"region");}}/>}
        {run.capabilities.pdecomp !== undefined && <Pressure visible={focused===".pressure"&&inspector&&!clean} run={run} t={q.t}
          start={()=>{setPlaying(false);setFollow(false);}} redraw={()=>setRetry(n=>n+1)}/>}
        {toolShown && <div className={packageCard(packageTool.key).slice(1)}><PackageTool key={packageTool.key} tool={packageTool}
          view={{source:run.source,t:shown?.t??q.t,field:currentMap.fill,level:currentMap.fk,...toolPoint}}
          pick={fk=>updateMap({...currentMap,fk})} open={(path,follow)=>openDataset(path,false,follow,true)}/></div>}
        <ExportSection solo={solo!==undefined} canSave={!storm.busy && !parcels.preview && !!shown && shown===q && !refreshing}
          save={saveExplore} saveLayout={arranged?saveReusable:undefined} load={file=>void loadExplore(file)} refreshing={refreshing}
          targets={targets} target={target} choose={setTarget} capture={capture}
          figure={exportIndex===undefined?undefined:{run:()=>saveFigure(exportIndex),
            label:target+(parcelFrame(exportIndex) && q.parcels?" JSON + active parcel set":" figure JSON"),
            disabled:figureDisabled(exportIndex)}}
          toFigures={target==="Series" && !plotsState[0].length?undefined:{target,again:`${studio} ${sent}`,
            disabled:exportIndex===undefined?imageDisabled:figureDisabled(exportIndex),reason:exportIndex===undefined?undefined:figureReason(exportIndex),
            plots:target==="Series"?plotChoices(plotsState[0]).map(c=>c.label):undefined,send:(to,rev,plot)=>toFigures(target,to,rev,plot)}}
          png={{run:exportMap,label:triptych?"Three-map PNG":exportIndex===undefined?undefined:target+" PNG without badges",
            disabled:imageDisabled,missing:exportIndex===undefined?target==="Parcels"||(target==="Series"&&!host("series")):!layer(exportIndex)}}/>
        <SettingsSection prefs={prefs} keep={keepPrefs} interval={interval} checked={checked}
          setInterval={seconds=>{setIntervalSeconds(seconds);keepPrefs({interval:seconds});}}
          setSpeed={v=>{keepPrefs({speed:v});setSpeed(v);}} setEnd={v=>{keepPrefs({end:v});setEnd(v);}}
          setGrid={on=>{keepPrefs({grid:on});if(grid.current){grid.current.checked=on;redraw();}}}
          place={(pinnedSide,place)=>{keepPrefs({pinned:pinnedSide,side:place});pin(pinnedSide);dock(place==="left");resetPosition(side.current);}}
          layout={{canSave:arranged,save:()=>{keepPrefs({layout:saveLayout(ws)});setNotice("Default layout saved for "+count+(count>1?" maps":" map")+".");}}}
          performance={prefs.performance && inspector && !clean && focused===".settings-section" && <Performance clearFrames={()=>clearFrames(n=>n+1)} source={run.source} last={lastMap} notice={setNotice}/>}/>
      </aside>
      {soundingView && host("sounding") && createPortal(soundingView,host("sounding")!)}
      <SoundingSplit layout={layout} picking={sampling===true} sounding={!host("sounding") && soundingView}>
      <div className="views">
      <div ref={panelGroup} className={arranged ? "panels arranged tree" : "panels"} data-full={arranged && !!ws.full}>
        {arranged && views>1 && <SplitBars tree={layoutTree} label={viewName} change={tree=>setWs(w=>({...w,tree}))}/>}
        {panel(0)}
        {arranged && panels(q).map((_,i)=>panel(i+1))}
        {arranged && ws.tiles.map(tile=><TilePane key={tile.id} {...{tile,ws,setWs,rearrangeable,dropAt,setDropAt,focused,setTarget,selectTool,
          closeScene,closeSoundings,closeSection,closeView}} line={!!q.line} rect={placed.rects[tile.id]} host={hostRef[tile.kind]}
          others={viewPlaces} move={rearrange} kindMenu={kindMenu(tile.id,tile.kind)}/>)}
        {triptych && <>{panel(1)}{panel(2)}</>}
        {q.scene && host("scene") && createPortal(<ScenePane run={run} canvas={sceneCanvas} scene={scene} frame={sceneFrame}
          shown={shown} q={q} owner={owner} setHover={setHover} parcels={parcels}
          parcelIds={parcelIds} setParcelIds={setParcelIds} parcelField={parcelField} setParcelField={setParcelField}
          streamSelection={streamSelection} setStreamSelection={setStreamSelection} notice={setNotice} inspect={inspect}
          inset={prefs.inset} moves={moves} mapCanvas={canvasRef.current} mapView={map.current?.view} revision={viewRevision}
          storm={sceneStorm.current} surface={surface} err={err} stage={stage} levelLabel={levelLabel}
          planesHidden={!!(planes && shownLine && sceneFrame===shown && displayedSection?.section && displayedSection.t!==shown?.t)}/>,
          host("scene")!)}
      </div>
      </div>
      </SoundingSplit>
      </div>
      <Timeline labels={run.time_labels} t={q.t} shown={shownLabel} failed={timeFailed} error={!!err}
        playing={playing} end={end} speed={speed} follow={follow} available={available} refreshing={refreshing}
        play={play} step={step}
        seek={t => { parcels.play(0); setQ(p => ({ ...p, t })); }}
        setEnd={setEnd} setSpeed={setSpeed} setFollow={on => {
          setPlaying(false); setFollow(on);
          if (on) setQ(p => ({ ...p, t: nt - 1 }));
        }}
        refresh={refresh} retry={() => setRetry(n => n + 1)} skip={skip} />
      {reference && visibleReference && <PinnedReference reference={reference}
        hide={()=>showReference(false)} unpin={()=>setReference(undefined)}/>}
      <StatusBar items={trayItems} hover={hover} notice={notice} active={active} offline={offline} err={err} timeFailed={timeFailed}
        retry={()=>setRetry(n=>n+1)} reveal={reveal} sampling={sampling} toolHint={packageTool?.click} wholeDomain={()=>openScene()} measure={measure}
        performance={()=>{
          keepPrefs({performance:true});
          reveal(".settings-section");
          requestAnimationFrame(()=>side.current?.querySelector(".performance")?.scrollIntoView({block:"nearest"}));
        }}
        trackBusy={storm.busy} parcelsBusy={parcels.busy}
        swath={pending&&q.analysis?.reduce?{stage,cancel:()=>setQ({...q,analysis:undefined,bounds:undefined,cmap:undefined,log:undefined})}:undefined}
        trackError={!!storm.error&&focused!==".tracking"} parcelError={!!parcels.error&&focused!==".parcels"}
        sectionFields={drawing && !seeding && !sectionField ? contours : undefined} chooseSectionField={setSectionChoice} fillNot3d={fill3d===undefined}
        drawingPrompt={drawing ? (seeding ? "Drag a seed box" : !sectionField ? "Then choose A and B" :
          "Choose "+ends(addingSection.current?1+(q.cuts?.length??0):0)[drawing.length?1:0]+(q.line?"":" · section of "+sectionField)) : undefined}
        inspecting={!drawing&&!sampling&&!parcels.pick&&!measure} inspect={()=>{inspect();boxRef.current?.focus();}}/>
    </div>
  );
}
