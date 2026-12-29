import { useRef, useState, type Dispatch, type PointerEvent, type SetStateAction } from "react";
import type { MapQuery, Panel, RunInfo } from "../shared/api";
import { seedBox, type MapLabel } from "../shared/map";
import type { HoverStore } from "./hover";
import { CROSS, LAYERS } from "./inspectorCards";
import type { useParcels } from "./Parcels";
import type { Sample } from "./Soundings";
import type { Track, useTracking } from "./Tracking";
import type { Cut } from "./transects";
import type { Investigation } from "./useInvestigation";
import type { Canvases } from "./useMapCanvases";
import type { useMapNavigation } from "./useMapNavigation";
import { changePanel, panels, type TileKind, type Workspace } from "./workspace";

/** What a press on a map is for (a sample, a box, a section's ends, a measurement; none: panning), and
 * how far it has come. */
export function usePointing() {
  const [sampling,setSampling]=useState<boolean|"region"|"track"|"scene"|"label"|"tool">(false);
  const [toolPoint,setToolPoint]=useState<{x:number;y:number}>(); // (the last map click of a data type's tool)
  const sampleStart=useRef<{point:[number,number];px:number;py:number;t:number;group?:Sample["group"]}|null>(null);
  const [seeding,setSeeding]=useState(false);
  const [drawing, setDrawing] = useState<null | [] | [number, number]>(null);
  // a measurement, A then B; it never changes the data
  const [measure, setMeasure] = useState<null | number[]>(null);
  const addingSection=useRef(false);
  const [preview,previewBox]=useState<ReturnType<typeof seedBox>>();
  const [ghost,setGhost]=useState<[number,number]>(); // a fix being dragged into place
  const boxPointer=useRef<number|null>(null);
  return {sampling,setSampling,toolPoint,setToolPoint,sampleStart,seeding,setSeeding,drawing,setDrawing,measure,setMeasure,
    addingSection,preview,previewBox,ghost,setGhost,boxPointer};
}

/** Presses and drags on a map, by what they are for (usePointing). */
export function mapPointer({
  pointing, navigation, canvases, investigation, run, q, setQ, shown, nt, ws, setWs, arranged, views, items, triptych, onMap,
  storm, parcels, samples, sectionField, setNotice, setHover, setDraft, selectTool, reveal, openView, openScene, showSoundings }: {
  pointing: ReturnType<typeof usePointing>; navigation: ReturnType<typeof useMapNavigation>; canvases: Canvases;
  investigation: Investigation; run: RunInfo; q: MapQuery; setQ: Dispatch<SetStateAction<MapQuery>>; shown: MapQuery | null;
  nt: number; ws: Workspace; setWs: Dispatch<SetStateAction<Workspace>>; arranged: boolean; views: number; items: Panel[];
  triptych: boolean; onMap: boolean; storm: ReturnType<typeof useTracking>; parcels: ReturnType<typeof useParcels>; samples: Sample[];
  sectionField?: string; setNotice: (text: string) => void; setHover: HoverStore["set"];
  setDraft: (draft: { label: MapLabel; t: number }) => void; selectTool: (card: string) => void; reveal: (card: string) => void;
  openView: (kind: TileKind, id?: string, side?: "right" | "bottom") => void; openScene: (box: RunInfo["extent"]) => void;
  showSoundings: (on: boolean) => void;
}) {
  const {sampling,setSampling,setToolPoint,sampleStart,seeding,drawing,setDrawing,measure,setMeasure,addingSection,previewBox,
    setGhost,boxPointer}=pointing;
  const {drag,boxing,eventMap,zoomBox,keepOwn,askWindow}=navigation;
  const {map,settle,displayed,redraw}=canvases;
  const {anchors,setAnchors,setRegion,setRegionGroup,setSectionOwner}={...investigation,...investigation.state};
  const selecting=sampling || (seeding && !!drawing);
  function cancelDrag() {
    if(drag.current?.next) redraw();
    drag.current=null;
    boxing.current=null;
    if(boxPointer.current!==null && drawing && seeding) setDrawing([]);
    sampleStart.current=null;
    boxPointer.current=null;
    previewBox(undefined);
    setGhost(undefined);
  }
  function dragBox(e:PointerEvent, finish=false) {
    if(!selecting || boxPointer.current!==e.pointerId) return;
    const sample=sampleStart.current;
    const start=sample?.point ?? drawing;
    if(!start?.length) return;
    const r=e.currentTarget.getBoundingClientRect();
    const end=eventMap(e).toKm(e.clientX-r.left,e.clientY-r.top);
    const click=sample && Math.hypot(e.clientX-sample.px,e.clientY-sample.py)<4;
    const box=click ? undefined : seedBox(start,end,run.extent);
    if(!finish) return sampling==="track" ? setGhost(end) : sampling==="tool" ? undefined : previewBox(box);
    cancelDrag();
    if(sample && sampling==="track") {
      const advance=storm.advance && sample.t+1<nt;
      if(!advance) setSampling(false);
      if(shown===q && sample.t===shown.t) {
        const t=sample.t;
        void storm.edit(t,"place",{point:{x:end[0],y:end[1]}}).then(ok=>{
          if(ok && advance) setQ(prev=>prev.t===t?{...prev,t:t+1}:prev);
        });
      }
    } else if(sample && sampling==="scene") {
      if(box) openScene(box);
    } else if(sample && sampling==="tool") {
      setToolPoint({x:end[0],y:end[1]});
    } else if(sample && sampling==="region") {
      if(box) {setRegionGroup(sample.group);setRegion(box);setSampling(false);}
    } else if(sample && sampling) {
      const [a,b,c,d]=run.extent;
      const [sx,sy]=sample.point;
      if(click ? sx<a || sx>b || sy<c || sy>d : !box) {
        setNotice("Click inside the grid or drag a rectangle across it.");
        return;
      }
      const [x,y]=box ? [(box[0]+box[1])/2,(box[2]+box[3])/2] : sample.point;
      setAnchors([...anchors,{x,y,box,t:sample.t,group:sample.group}]);
      showSoundings(true);
      if(samples.length>=3) setSampling(false);
    } else if(box && q.stream) {
      setQ({...q,stream:{...q.stream,box}});
      setDrawing(null);
    }
  }
  /** track: the storm track of the map; drawnTime: the output it shows; otherRun: its data is another run's. */
  function pointerDown(e:PointerEvent<HTMLElement>,{linked,id,drawnTime,track,otherRun}:{
    linked:number;id:string;drawnTime:number;track:Track;otherRun:boolean}) {
    if (e.button !== 0 || (e.target as Element).closest(".error")) return;
    e.currentTarget.focus();
    if(arranged && id && ws.selected!==id) setWs(w=>({...w,selected:id}));
    if(!onMap && !sampling && !drawing && !measure && !parcels.pick) selectTool(LAYERS); // (not while placing a 3D box)
    if(sampling==="label") {
      const canvas=eventMap(e);
      if(!canvas.data) {setNotice("Choose a map with a displayed output.");return;}
      const r=e.currentTarget.getBoundingClientRect();
      const [x,y]=canvas.toKm(e.clientX-r.left,e.clientY-r.top);
      const [a,b,c,d]=run.extent;
      if(x<a || x>b || y<c || y>d) {setNotice("Place the label inside the grid.");return;}
      setSampling(false);setNotice("");setHover(null);
      setDraft({label:{x,y,text:"",group:items[linked]?.selectionGroup},t:canvas.data.labelTime??canvas.data.t});
      return;
    }
    if((otherRun) && (sampling || parcels.pick || drawing)) {
      setNotice("Use a map of the open run for selections and diagnostics.");
      return;
    }
    if(linked && triptych && (sampling || parcels.pick || drawing)) {
      setNotice("Use map A for selections and diagnostics.");
      return;
    }
    if (sampling && shown) {
      if(!e.isPrimary) return;
      if(!eventMap(e).data) {setNotice("This panel has no output to sample.");return;}
      if(sampling==="track" && drawnTime!==shown.t) {
        setNotice("Place fixes on a map at the current timeline output.");
        return;
      }
      if(sampling==="track" && track!==storm.current) {
        setNotice("Place fixes on a map showing the active storm.");
        return;
      }
      setNotice("");
      const r=e.currentTarget.getBoundingClientRect();
      const [x,y]=eventMap(e).toKm(e.clientX-r.left,e.clientY-r.top);
      const [a,b,c,d]=run.extent;
      if(sampling!==true && (x<a || x>b || y<c || y>d)) return;
      boxPointer.current=e.pointerId;
      sampleStart.current={point:[x,y],px:e.clientX,py:e.clientY,t:drawnTime,group:items[linked]?.selectionGroup};
      e.currentTarget.setPointerCapture(e.pointerId);
      setHover(null);
      return;
    }
    if (parcels.pick) {
      const r=e.currentTarget.getBoundingClientRect();
      const [x,y]=eventMap(e).toKm(e.clientX-r.left,e.clientY-r.top);
      const output=eventMap(e).data?.t;
      if(output===undefined) {setNotice("This panel has no output to sample.");return;}
      void parcels.click(x,y,output);
      return;
    }
    if (measure) {
      const r=e.currentTarget.getBoundingClientRect();
      const point=eventMap(e).toKm(e.clientX-r.left,e.clientY-r.top);
      setMeasure(measure.length===2?[...measure,...point]:point);
      return;
    }
    if (drawing) {
      const r = e.currentTarget.getBoundingClientRect();
      const [x, y] = eventMap(e).toKm(e.clientX - r.left, e.clientY - r.top);
      const [xmin, xmax, ymin, ymax] = run.extent;
      if (x < xmin || x > xmax || y < ymin || y > ymax) return;
      if (seeding) {
        if (!e.isPrimary) return;
        boxPointer.current=e.pointerId;
        e.currentTarget.setPointerCapture(e.pointerId);
        setHover(null);
        setDrawing([x,y]);
      } else if (!sectionField) setNotice("Choose a 3D field for the section first.");
      else if (!drawing.length) setDrawing([x, y]);
      else if (drawing[0] !== x || drawing[1] !== y) {
        const drawn:Cut["line"]=[drawing[0],drawing[1],x,y];
        if(addingSection.current && q.line) {
          if((q.cuts?.length??0)>=3) {setDrawing(null);return;}
          setQ({...q,cuts:[...q.cuts??[],drawn]});
          addingSection.current=false;
        } else {
          if(!q.line) openView("section",id,views===1?"bottom":undefined);
          setSectionOwner(id);
          setQ({ ...q, relative:undefined, line:drawn, section: sectionField });
        }
        reveal(CROSS);
        setDrawing(null);
      }
      return;
    }
    e.currentTarget.setPointerCapture(e.pointerId);
    if (e.shiftKey) {
      const r=e.currentTarget.getBoundingClientRect();
      boxing.current={point:eventMap(e).toKm(e.clientX-r.left,e.clientY-r.top),x:e.clientX,y:e.clientY};
      return;
    }
    drag.current = { panel:linked,offset:displayed.current.centers[linked-1]?panels(q)[linked-1]?.offset:undefined,x: e.clientX, y: e.clientY, v: { ...eventMap(e).view }, first: { ...map.current!.view } };
  }
  function pointerUp(e:PointerEvent,linked:number) {
    const box=boxing.current;
    if(box) {
      const r=e.currentTarget.getBoundingClientRect();
      const to=seedBox(box.point,eventMap(e).toKm(e.clientX-r.left,e.clientY-r.top),run.extent);
      cancelDrag();
      if(to && Math.hypot(e.clientX-box.x,e.clientY-box.y)>=4) zoomBox(linked,to);
      return;
    }
    const offset=drag.current?.next, own=drag.current?.own;
    if(offset) setQ(p=>changePanel(p,linked,{...panels(p)[linked-1],offset}));
    if(own) keepOwn(linked,own,0);
    if(drag.current?.moved && settle.current!==undefined) askWindow(); // (not asked already while held still)
    drag.current=null;
    dragBox(e,true);
  }
  return {selecting,cancelDrag,dragBox,pointerDown,pointerUp};
}
