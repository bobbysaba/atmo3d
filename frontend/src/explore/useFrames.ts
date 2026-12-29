import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { FrameCache, fetchMap, mapUrl, MissingPanelOutput, panelTime, windList, type Bounds, type MapQuery, type RunInfo } from "../shared/api";
import { sameGeometry, sceneQueries, surfaces } from "../shared/Layers";
import type { Level as LevelValue } from "../shared/level";
import { aligned, recolour, type MapCanvas } from "../shared/map";
import { displayOnly } from "../shared/parcelData";
import type { Camera, restore } from "./explore";
import { session } from "./exploreStart";
import type { HoverStore } from "./hover";
import { Latest, Lookahead, playbackPixels, screenPixels, scrubNext, sharper } from "./latest";
import { stepRate, type MapTiming, type Prefs } from "./Preferences";
import { preload } from "./preload";
import { footprint } from "./SceneInset";
import * as timing from "./timing";
import { centered, relativeLine, type Track, type useTracking } from "./Tracking";
import type { Cut } from "./transects";
import type { Canvases } from "./useMapCanvases";
import type { SceneState } from "./useSceneState";
import { contourStyleOnly, needsView, panelQuery, panels, rangeOnly, stepOnly, viewOnly, type Workspace } from "./workspace";

export type MapResult = Awaited<ReturnType<typeof fetchMap>>;

/** Reading what the query asks for and drawing it: every map, its overlays, the section and the 3D
 * view, as one frame that a newer query replaces; and, in playback, reading the next one ahead. */
export function useFrames({
  run, q, base, shown, setShown, setShownLabel, prefs, ws, owner, maximized, nt, end, retry, refreshing, follow, playing,
  setPlaying, speed, solo, setSolo, err, setErr, setStage, setHover, triptych, tracks, primaryTrack, primaryIndex, storm, line,
  sectionTime, sceneVisible, volumeReads, canvases, sceneState, sectionData, extraSections, restoring, rev, requested, resume,
  onSurface, dragging }: {
  run: RunInfo; q: MapQuery; base: MapQuery; // (base: q as it is edited, before what the storm and the run add to it)
  shown: MapQuery | null; setShown: (q: MapQuery) => void; setShownLabel: (label?: string) => void;
  prefs: Prefs; ws: Workspace; owner: number; maximized?: string; nt: number; end: string; retry: number;
  refreshing: boolean; follow: boolean; playing: boolean; setPlaying: (on: boolean) => void; speed: number;
  solo?: number; setSolo: (i?: number) => void; err: string; setErr: (text: string) => void; setStage: (text: string) => void;
  setHover: HoverStore["set"]; triptych: boolean; tracks: Track[]; primaryTrack: Track; primaryIndex: number;
  storm: ReturnType<typeof useTracking>; line: MapQuery["line"]; sectionTime?: number; sceneVisible?: boolean;
  volumeReads?: string; canvases: Canvases; sceneState: SceneState;
  sectionData: RefObject<MapResult["data"] | undefined>; extraSections: RefObject<Cut[]>;
  restoring: RefObject<ReturnType<typeof restore> | null>; rev: RefObject<number>; requested: RefObject<number>;
  resume: RefObject<boolean>; onSurface: RefObject<(() => void) | undefined>; dragging: () => boolean;
}) {
  const {map,linkedMaps,canvasRef,linkedCanvases,framing,displayed,drawnQueries,moved,place,redraw,reshape,paneBox,
    setViewRevision}=canvases;
  const {scene,sceneCanvas,sceneFrame,setSceneFrame,sceneStorm,deferredCamera,setCamera,setSurface}=sceneState;
  const [cacheEpoch,clearFrames]=useState(0);
  const frameCache=useMemo(()=>new FrameCache(prefs.frameMiB*1024*1024),[run,retry,cacheEpoch,prefs.frameMiB]);
  const aheadMaps = useRef(new Map<number, Lookahead<MapResult>>());
  const aheadVolume = useRef<AbortController | undefined>(undefined);
  useEffect(() => {
    const pending = aheadMaps.current;
    return () => {
      for (const job of pending.values()) job.clear();
      pending.clear();
      aheadVolume.current?.abort();
      onSurface.current = undefined;
    };
  }, [playing, speed, refreshing, frameCache, q.scene, sceneVisible]);
  const playingNow = useRef(playing);
  playingNow.current = playing;
  const latest = useRef(new Latest());
  // Reuse the displayed reply on freeze without retaining closed panels.
  const panelKeys=useRef(new WeakMap<object,string>());
  const first = useRef(true);
  const steps=useRef<{t:number;at:number}[]>([]); // (when each new output drew: the step rate)
  const [lastMap, setLastMap] = useState<MapTiming>();
  const [manualFrame,setManualFrame]=useState<MapQuery>();
  const [separateMaps,setSeparateMaps]=useState(false);
  const [waiting,setWaiting]=useState<number[]>([]);
  const drawnFor=useRef(""); // (what the displayed frame was read for, besides its query)
  const previewMaps=prefs.preview && playing && speed===0 &&
    !q.scene && !line && !panels(q).length && !q.analysis && !q.comparison && !q.ensemble &&
    !q.overlays?.some(o=>!o.hidden);
  const mapPixels=playbackPixels(q.maxpix,previewMaps,q.t,nt,end);
  // A still map whose cells were thinned to maxpix is asked for once more at the screen's own pixels.
  const [sharp,setSharp]=useState<MapQuery>();
  const sharpen=sharp===q, unsharp=useRef<MapQuery>(undefined); // (unsharp: the map whose sharpening failed)
  const screen=()=>screenPixels([canvasRef.current,...linkedCanvases.current].map(c=>c?Math.max(c.width,c.height):0),q.maxpix);
  useEffect(()=>{
    if(!prefs.sharpen || playing || refreshing || err || shown!==q || sharpen || unsharp.current===q || solo!==undefined || q.analysis || q.comparison || q.ensemble) return;
    const id=window.setTimeout(()=>{
      const want=screen();
      if(want>q.maxpix && !dragging() && [map.current,...linkedMaps.current].some(c=>c?.data &&
        sharper({cells:Math.max(c.data.xc.length,c.data.yc.length),stride:c.data.window.stride},want))) setSharp(q);
    },500);
    return ()=>clearTimeout(id);
  },[prefs.sharpen,playing,refreshing,err,shown,q,sharpen,solo]);
  // All requests for a frame share one revision and abort signal.
  useEffect(() => {
    const ticket = latest.current.next();
    const t0 = performance.now();
    requested.current = t0;
    rev.current = ticket.rev;
    onSurface.current = undefined;
    setStage("");
    setErr("");
    if(sceneVisible && shown?.scene && sceneFrame===shown && scene.current && !restoring.current &&
       (shown.surfaces!==q.surfaces || shown.exag!==q.exag) && sameGeometry(shown,q)) {
      scene.current.vertical(q.ztop??15,q.exag??1);
      scene.current.style(surfaces(q));
      setSceneFrame(q);
      ticket.done();
      setShown(q);
      return ticket.cancel;
    }
    if(!manualFrame && shown && (!q.scene || (sceneVisible && sceneFrame===shown)) && !restoring.current && displayOnly(shown,q)) { // (a parcel set restyled: geometry follows)
      if(q.scene) setSceneFrame(q);
      ticket.done();
      setShown(q);
      return ticket.cancel;
    }
    if(!manualFrame && shown && (!q.scene || (sceneVisible && sceneFrame===shown)) && !restoring.current && contourStyleOnly(shown,q)) {
      map.current?.setWindLook(windList(q));
      panels(q).forEach((_,i)=>linkedMaps.current[i]?.setWindLook(windList(panelQuery(q,i+1))));
      if(q.scene) setSceneFrame(q);
      ticket.done();
      setShown(q);
      redraw();
      return ticket.cancel;
    }
    if(!manualFrame && shown && (!q.scene || (sceneVisible && sceneFrame===shown)) && !restoring.current && rangeOnly(shown,q)) {
      const ranges=(query:MapQuery,i:number)=>{
        const p=panelQuery(query,i);
        return [p.bounds,...p.overlays?.filter(o=>!o.hidden).map(o=>o.bounds)??[]];
      };
      const canvases=[map.current,...linkedMaps.current.slice(0,panels(q).length)];
      const frames=canvases.map((c,i)=>c?.data ? recolour(c.data,ranges(shown,i),ranges(q,i)) : null);
      if(!frames.includes(undefined)) {
        frames.forEach((d,i)=>d && canvases[i]!.setColours(d));
        drawnQueries.current=[q,...panels(q).map((_,i)=>panelQuery(q,i+1))];
        setSolo(undefined);
        if(q.scene) setSceneFrame(q);
        ticket.done();
        setShown(q);
        redraw();
        return ticket.cancel;
      }
    }
    const renderer = sceneVisible ? import("./scene").catch(() => { // (an update replaces the file an open page names)
      throw Error("The 3D view could not load. If atmo3d was updated or rebuilt, reload this page."); }) : null;
    const previous=displayed.current;
    // Only the window moved since the displayed frame: keep its section, 3D view and fixed maps.
    const readFor=JSON.stringify([run.source,retry,owner,maximized,sceneVisible]);
    const steady=!!shown && viewOnly(shown,q) && (!manualFrame || viewOnly(manualFrame,q)) && !restoring.current &&
      drawnFor.current===readFor && tracks.length===previous.tracks.length && tracks.every((t,i)=>t===previous.tracks[i]);
    const section=steady && line && JSON.stringify(line)===JSON.stringify(previous.line) ? sectionData.current??map.current?.data : undefined;
    const kept=section?.section ? section : undefined;
    const keepScene=steady && sceneVisible && !!scene.current && !!sceneFrame && viewOnly(sceneFrame,q);
    const from=previous.following && previous.index===primaryIndex && !restoring.current?previous.fix:undefined;
    const to=primaryTrack[q.t];
    let shifted: MapQuery["view"];
    if(map.current && q.view && !framing.current && !restoring.current) {
      const {x0:a,x1:b,y0:c,y1:d}=map.current.view;
      const move=storm.following && from && to;
      const dx=move?to.x-from.x:0, dy=move?to.y-from.y:0;
      shifted=[a+dx,b+dx,c+dy,d+dy];
    }
    const fetchPanel = (query: MapQuery,view=shifted) => fetchMap(view?{...query,view}:query, ticket.signal, run.source, session, ticket.rev,false,frameCache);
    const linked = panels(q);
    const pixels=sharpen?screen():q.maxpix;
    // Playback may keep each Auto range as displayed, so colours mean the same in every frame.
    const holding=prefs.holdRange && playing && !triptych && !!shown && stepOnly(shown,q);
    const heldRange=(canvas:MapCanvas|null|undefined,nth:number,field:string,k:LevelValue,bounds?:Bounds):Bounds|undefined=>{
      const l=holding && !bounds ? canvas?.data?.layers.filter(l=>l.kind==="fill")[nth] : undefined;
      return l && l.field===field && l.k===k && l.lo!==null && l.hi!==null && l.lo<l.hi ? [l.lo,l.hi] : bounds;
    };
    const cut=holding && line && q.sectionStyle?.low===undefined ? (sectionData.current??map.current?.data)?.section : undefined;
    const sectionStyle=cut && cut.lo<cut.hi ? {...q.sectionStyle,low:cut.lo,high:cut.hi} : q.sectionStyle;
    const predictable=!refreshing && !storm.following && !line &&
      !q.analysis && !q.comparison && !q.ensemble && !q.overlays?.some(o=>!o.hidden);
    const fast=playing && speed===0 && predictable;
    const ahead=playing && !refreshing && !q.analysis && !restoring.current;
    const stepping=predictable && !sharpen && !playing && !follow && !restoring.current && !q.scene && !linked.length;
    const nextStep=stepping ? scrubNext(shown?.t,q.t,nt) : undefined;
    const predictions = new Map<number,MapQuery>();
    const key=(frame:MapQuery,rev:number)=>JSON.stringify([run.source,rev,mapUrl(frame)]);
    let started=t0;
    const playbackPanel=(index:number, frame:MapQuery) => {
      if((!ahead && !stepping) || frame.analysis) return fetchPanel(frame,frame.view);
      const predicted=aheadMaps.current.get(index)?.take(key(frame,ticket.rev),ticket.signal);
      if(fast && predicted) started=Math.min(started,predicted.started);
      if(ahead && q.t+1<nt && frame.t+1<nt) {
        const t=frame.t+1, next={...frame,t};
        if(index===0) next.maxpix=playbackPixels(q.maxpix,previewMaps,t,nt,end);
        if(index<=0) {
          const fix=primaryTrack[t];
          if(storm.following && to && fix && frame.view) {
            const [x0,x1,y0,y1]=frame.view, dx=fix.x-to.x, dy=fix.y-to.y;
            next.view=[x0+dx,x1+dx,y0+dy,y1+dy];
          }
          if(index===0 && frame.line)
            next.line=relativeLine({...q,t},tracks[owner]??storm.current,run.extent);
        }
        next.motion=tracks[Math.max(index,0)]?.[t]?.motion;
        predictions.set(index,next);
      }
      return predicted?.result ?? fetchPanel(frame,frame.view);
    };
    const manual=!playing && !follow && !restoring.current && !triptych && !(storm.following && from && to && shown?.t!==q.t);
    // Event-relative subtraction needs the comparison times in the combined request.
    const events=q.comparison?.events??q.ensemble?.events;
    const splitSection=!!line && !kept && (sectionTime!==q.t || (manual && !events));
    const independent=manual && !sharpen && !q.cuts?.length && !extraSections.current.length && (linked.length>0 || splitSection || !!q.scene);
    const reuse = !independent && !holding && linked.length > 0 && !linked[0].folder && !linked[0].layers && !linked[0].view && !q.wind && !linked[0].offset && linked[0].dt === undefined && linked[0].hold === undefined && linked[0].field === q.contour &&
      linked[0].k === q.ck && !linked[0].bounds && !linked[0].cmap && !linked[0].log;
    // (a restored window is reshaped to map 1's pane when it is drawn)
    const restored=q.view && !shifted && !framing.current ? reshape({x0:q.view[0],x1:q.view[1],y0:q.view[2],y1:q.view[3]}) : undefined;
    const whole:MapQuery["view"]=restored ? [restored.x0,restored.x1,restored.y0,restored.y1] : q.view;
    const centers:([number,number]|undefined)[]=[];
    const extra = linked.slice(reuse ? 1 : 0).map((item,i) => {
      const { field, k, cmap,log,offset }=item;
      const index=i+Number(reuse), canvas=linkedMaps.current[index];
      const bounds=item.hold===undefined ? heldRange(canvas,0,field,k,item.bounds) : item.bounds;
      const pt=panelTime(item,q.t,nt), box=item.view??shifted??whole;
      if(maximized && !needsView(ws,ws.ids[index+1],line?ws.ids[owner]:undefined)) return Promise.resolve(null);
      if(pt===undefined) { return Promise.resolve(null); } // (a gap)
      const fix=tracks[index+1][pt], view=box && paneBox(index,item.view ?? centered(box,fix,offset));
      if(!item.view && box && fix && offset) centers[index]=[fix.x+offset[0],fix.y+offset[1]];
      const {overlays, ...layers}=item.layers??{wind:q.wind,winds:q.winds};
      const match={panelFolder:item.folder,panelEvents:item.panelEvents,panelTolerance:item.panelTolerance};
      const query:MapQuery={...match,bounds,cmap,log,motion:fix?.motion,
        mode:"map",t:pt,view,maxpix:pixels,fill:field,fk:k,contour:"",ck:0,levels:"",...layers};
      const request=async()=>{
        const active=overlays?.filter(o=>!o.hidden)??[];
        const baseJob=item.hold===undefined && !offset && !storm.following && !query.analysis
          ? playbackPanel(index+1,query) : fetchPanel(query,view);
        const [result,...above]=await Promise.all([baseJob,...active.map((o,j)=>
          fetchPanel({mode:"map",...match,t:pt,view,maxpix:pixels,fill:o.field,fk:o.k,bounds:item.hold===undefined ? heldRange(canvas,j+1,o.field,o.k,o.bounds) : o.bounds,cmap:o.cmap,log:o.log,mask:o.mask,motion:fix?.motion,contour:"",ck:0,levels:""},view))]);
        if(above.some(r=>r.data.panel_source!==result.data.panel_source || r.data.panel_t!==result.data.panel_t || !aligned(result.data,r.data))) throw Error("Linked overlay grid differs from its fill.");
        if(!above.length) return result;
        return {bytes:result.bytes+above.reduce((sum,r)=>sum+r.bytes,0),data:{...result.data,
          layers:[...result.data.layers,...above.map((r,j)=>({...r.data.layers[0],opacity:active[j].opacity}))]}};
      };
      const key=JSON.stringify([run.source,{...query,maxpix:q.maxpix},overlays]); // (a sharpened map is still the same map)
      const drawn=linkedMaps.current[index]?.data;
      if(!sharpen && (item.hold!==undefined || steady) && drawn && panelKeys.current.get(drawn)===key)
        return Promise.resolve({data:drawn,bytes:0});
      return request().then(result=>{
        panelKeys.current.set(result.data,key);
        return result;
      });
    });
    const visible = q.overlays?.filter(o=>!o.hidden) ?? [];
    const overlayJobs = visible.map((o,i)=>{
      const layer:MapQuery={mode:"map",t:q.t,view:shifted??q.view,maxpix:pixels,
        fill:o.field,fk:o.k,bounds:heldRange(map.current,i+1,o.field,o.k,o.bounds),cmap:o.cmap,log:o.log,mask:o.mask,motion:q.motion,contour:"",ck:0,levels:""};
      // Negative slots keep at most two extra fills alongside the next frame.
      return ahead && i<2 ? playbackPanel(-1-i,layer) : fetchPanel(layer);
    });
    const meshes = (sceneVisible && !keepScene?sceneQueries(q):[]).map(query=>fetchMap(query,ticket.signal,run.source,session,ticket.rev,false,frameCache));
    const primary = q.mode === "linked" && !reuse ? {...q, mode:"map" as const} : q;
    setWaiting(independent?[0,...linked.map((_,i)=>i+1)]:[]);
    setSeparateMaps(independent);
    let panelDrawMs=0;
    const ready=(index:number)=>{
      setWaiting(old=>old.filter(i=>i!==index));
      if (map.current) {
        const start=performance.now();
        const canvas=place(false,index).at(-1)!;
        moved.current.delete(canvas);
        canvas.draw();
        panelDrawMs+=performance.now()-start;
        setViewRevision(n=>n+1);
      }
      setHover(null);
    };
    const secondary=extra.map(async(job,i)=>{
      const index=i+Number(reuse);
      const result=await job.catch(e=>{
        if(e instanceof MissingPanelOutput) return null;
        if(independent && ticket.current()) setWaiting(old=>old.filter(n=>n!==index+1));
        if(independent && ticket.current()) throw Error("Map "+(index+2)+" · "+String(e.message??e));
        throw e;
      });
      if(independent && ticket.current()) {
        const canvas=linkedMaps.current[index];
        drawnQueries.current[index+1]=panelQuery(q,index+1);
        if(result) canvas.setData(result.data,[],windList(drawnQueries.current[index+1]));
        else canvas.clear();
        displayed.current.centers[index]=centers[index];
        displayed.current.tracks[index+1]=tracks[index+1];
        ready(index+1);
      }
      return result;
    });
    const query={...primary,bounds:heldRange(map.current,0,q.fill,q.fk,q.bounds),sectionStyle,maxpix:sharpen?pixels:mapPixels,line:splitSection||kept?undefined:line,view:shifted??primary.view};
    // Panes that draw map 1's reply (A, B and change; a shared contour) need every pane's window in it.
    if((reuse || triptych) && query.view) {
      const own=query.view, views=[own,...linkedCanvases.current.flatMap((c,i)=>c ? [paneBox(i,own)] : [])];
      query.view=[Math.min(...views.map(v=>v[0])),Math.max(...views.map(v=>v[1])),Math.min(...views.map(v=>v[2])),Math.max(...views.map(v=>v[3]))];
    }
    const primaryJob=playbackPanel(0,query);
    // Start speculative requests only after all visible panels have been submitted.
    // (a map sharpened in place leaves the next output loading)
    if(!sharpen) {
      for(const job of aheadMaps.current.values()) job.clear();
      aheadMaps.current.clear();
    }
    const predict=(index:number,next:MapQuery)=>{
      const job=new Lookahead<MapResult>();
      aheadMaps.current.set(index,job);
      job.start(key(next,ticket.rev+1),signal=>fetchMap(next,signal,run.source,session,ticket.rev+1,false,frameCache));
    };
    // One frame ahead keeps the visible transfer from competing with two downloads.
    if(fast) for(const [index,next] of predictions) predict(index,next);
    if(playing && !refreshing && volumeReads && q.t+1<nt) {
      // The surface stage means the current volume is ready. Overlap the next
      // volume read with meshing, keeping only one mesh computation in flight.
      onSurface.current=()=>{
        if(!ticket.current() || !playingNow.current) return;
        aheadVolume.current?.abort();
        const ctrl=aheadVolume.current=new AbortController();
        preload(run.source,q.t+1,true,ctrl.signal,volumeReads);
      };
    }
    const main=Promise.all([primaryJob,Promise.all(overlayJobs)]).then(([frame,overlays])=>{
      const {data}=frame;
      if(overlays.some(o=>!aligned(data,o.data))) throw Error("Overlay grid differs from the base fill. Choose matching fields or levels.");
      if(independent && ticket.current() && map.current) {
        map.current.setData(data,overlays.map((r,i)=>({layer:r.data.layers[0],opacity:visible[i].opacity})),windList(q));
        displayed.current.tracks[0]=primaryTrack;
        displayed.current.line=line;
        sectionData.current=kept;
        drawnQueries.current[0]=q;
        setManualFrame(q);
        setShownLabel(data.time_label);
        setSolo(undefined);
        ready(0);
      }
      return {frame,overlays};
    }).catch(e=>{
      if(independent && ticket.current()) setWaiting(old=>old.filter(n=>n!==0));
      if(independent && ticket.current()) throw Error("Map 1 · "+String(e.message??e));
      throw e;
    });
    const complete=splitSection && sectionTime!==undefined ? Promise.all([main,fetchMap(
      {...q,sectionStyle,line,t:sectionTime,motion:tracks[owner]?.[sectionTime]?.motion},ticket.signal,run.source,session,ticket.rev,!events,frameCache)])
      .then(([result,transect])=>{
        if(independent && ticket.current()) {
          sectionData.current=transect.data;
          setViewRevision(n=>n+1);
        }
        result.frame.bytes+=transect.bytes;
        return {...result,transect:transect.data};
      }) : main.then(result=>({...result,transect:kept}));
    // Parcel geometry follows the acknowledged frame. Keep it together with its scene.
    const earlyScene=independent && !q.parcels;
    const sceneJob=Promise.all([renderer,Promise.all(meshes)]).then(([module,more])=>{
      const drawScene=(camera?:Camera)=>{
        if(!module || !ticket.current()) return;
        if(keepScene) {setSceneFrame(q);return;}

        if(sceneCanvas.current) scene.current ??= module.scene(sceneCanvas.current,run,q.sceneBox,()=>setCamera(scene.current?.camera()));
        const frames = more.map(m=>m.data);
        const sceneData = frames[0];
        sceneStorm.current=footprint(frames.map(m=>m.xyz));
        scene.current?.vertical(q.ztop??15,q.exag??1);
        scene.current?.update(frames, surfaces(q), camera??deferredCamera.current);
        deferredCamera.current=undefined;
        setCamera(scene.current?.camera());
        setSurface(sceneData.time_label+" · σ "+(q.sigma ?? 0.5)+" · "+(sceneData.shells ? sceneData.shells.length+" volume surfaces · " : "")+(sceneData.stream_count===undefined?"":sceneData.stream_count+" streamlines · "+q.stream?.frame+"-relative · ")+frames.map((m,i)=>surfaces(q)[i].field+" = "+surfaces(q)[i].iso+
          (m.xyz ? ((m.stride??1)>1 ? " · every "+m.stride+" points" : "")+" · mesh step "+m.step : " · no surface")).join(" / ")+((sceneData.floorStride??1)>1?" · floor every "+sceneData.floorStride+" points":"")+(sceneData.note?" · "+sceneData.note:""));
        setSceneFrame(q);
      };
      if(earlyScene) drawScene();
      return {drawScene,more};
    });
    const cuts=!kept && line && sectionTime!==undefined ? (q.cuts??[]).map(async extra=>{
      const result=await fetchMap({...q,line:extra,sectionStyle,t:sectionTime,motion:tracks[owner]?.[sectionTime]?.motion},
        ticket.signal,run.source,session,ticket.rev,!events,frameCache);
      return {line:extra,...result};
    }) : [];
    Promise.all([complete, sceneJob, Promise.all(secondary),Promise.all(cuts)])
      .then(([{frame:{ data, bytes },overlays,transect},{drawScene,more},others,additional]) => {
      if (!ticket.current() || !map.current) return; // (a newer selection came first)
      setWaiting([]);
      const d0 = performance.now();
      const saved = restoring.current?.query === base ? restoring.current : null;
      let movedView=false;
      if (shifted && (shown?.t!==q.t || from!==to)) {
        const [x0,x1,y0,y1]=shifted, v=map.current.view;
        movedView=x0!==v.x0 || x1!==v.x1 || y0!==v.y0 || y1!==v.y1;
        map.current.view={x0,x1,y0,y1};
      }
      if (saved && q.view) {
        const [x0, x1, y0, y1] = q.view;
        framing.current = null;
        map.current.view = reshape({ x0, x1, y0, y1 });
      }
      restoring.current = null;
      if(!q.scene) deferredCamera.current=undefined;
      else if(!sceneVisible && saved?.camera) deferredCamera.current=saved.camera;
      if(!earlyScene) drawScene(saved?.camera);
      sectionData.current=transect;
      if(!kept) extraSections.current=additional;
      for(const cut of additional) bytes+=cut.bytes;
      drawnQueries.current=[q,...linked.map((_,i)=>panelQuery(q,i+1))];
      if (reuse) {
        const contour = data.layers.find(l => l.kind === "contour")!;
        linkedMaps.current[0].setData({ ...data, layers: [{ ...contour, kind: "fill" }] });
      }
      others.forEach((result, i) => {
        if(independent) {bytes+=result?.bytes??0;return;}
        if(!result) { linkedMaps.current[i + Number(reuse)].clear(); return; }
        linkedMaps.current[i + Number(reuse)].setData(result.data,[],windList(drawnQueries.current[i+Number(reuse)+1]));
        bytes += result.bytes;
      });
      for (const r of [...more,...overlays]) bytes+=r.bytes;
      displayed.current={tracks,line,index:primaryIndex,active:storm.index,following:storm.following,fix:to??from,centers};
      let primaryData=data;
      if(data.pair) {
        const {a,b,t,time,time_label}=data.pair;
        linkedMaps.current[0].setData({...data,t,time,time_label,labelTime:data.t,layers:[b]});
        linkedMaps.current[1].setData({...data,layers:[data.layers[0]]});
        primaryData={...data,layers:[a,...data.layers.slice(1)]};
      }
      setSolo(undefined);
      if(!independent) map.current.setData(primaryData, overlays.map((r,i)=>({layer:r.data.layers[0],opacity:visible[i].opacity})),windList(q));
      if (!independent || movedView || saved) redraw();
      if(!sharpen) setHover(null);
      const draw = panelDrawMs + performance.now() - d0;
      ticket.done();
      drawnFor.current=readFor;
      setManualFrame(undefined);
      setShown(q);
      setShownLabel(data.time_label);
      setErr("");
      // Let heavier frames finish before spending bandwidth on the next output.
      if(!fast && playingNow.current && !document.hidden)
        for(const [index,next] of predictions) predict(index,next);
      requestAnimationFrame(() => {
        const total = performance.now() - started;
        // A drag can supersede many requests. Only speculate after a completed step.
        if(nextStep!==undefined && ticket.current() && !playingNow.current && !document.hidden)
          predict(0,{...query,t:nextStep});
        const seen=steps.current;
        if(seen.at(-1)?.t!==data.t) steps.current=[...seen.slice(-10),{t:data.t,at:performance.now()}];
        setLastMap({...data.server,draw,total,bytes,rate:stepRate(steps.current)});
        timing.mapUpdate({
          mode: q.mode ?? "map", t: data.t, field: q.fill, level: data.layers[0].level_text ?? `level ${q.fk}`, ...data.server, draw, total, bytes,
          superseded: latest.current.takeSuperseded(),
        });
        if (first.current) {
          first.current = false;
          timing.page((window as unknown as { buildMs: number }).buildMs);
        }
      });
    }).catch((e) => {
      if (e.name === "AbortError" || !ticket.current()) return;
      if (sharpen) { // (back to the usual pixels, where a lasting error is reported)
        unsharp.current = q;
        setSharp(undefined);
      } else {
        resume.current = playingNow.current;
        setPlaying(false);
        setErr(String(e.message ?? e));
      }
    });
    return ticket.cancel;
  }, [q, retry, run.source, maximized, owner, sceneVisible, mapPixels, sharpen]);
  return {manualFrame,separateMaps,waiting,lastMap,clearFrames};
}
