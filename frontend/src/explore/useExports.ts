import { useState, type Dispatch, type RefObject, type SetStateAction } from "react";
import { download, ensembleUrl, figureBlocker, mapTransfer, type Layer, type MapData, type MapQuery, type RunInfo } from "../shared/api";
import { send } from "../shared/figures";
import type { MapCanvas } from "../shared/map";
import type { useParcels } from "./Parcels";
import type { Chart } from "./Regional";
import { parcelLayers, plotChoices, plotsView, sceneView, sectionView as sendSection, soundingsView, stormTrack, type SendTo } from "../shared/sending";
import { snapshot } from "./snapshot";
import type { Figure } from "../studio/studio";
import type { useTracking } from "./Tracking";
import { triptychImage } from "./triptychImage";
import { contourList, panelQuery, panels } from "./workspace";

/** What leaves Explore: images of a view, its data for the Figures tab, and an ensemble's grid. */
export function useExports({
  run, q, shown, shownLabel, refreshing, solo, triptych, selected, target, owner, map, linkedMaps, canvasRef,
  linkedCanvases, scene, sceneCanvas, sceneFrame, sectionTime, displayedSection, markedLine, storm, parcels,
  parcelFrame, samples, soundingOptions, charts, layer, levelLabel, setNotice, showStudio, setSent }: {
  run: RunInfo; q: MapQuery; shown: MapQuery | null; shownLabel?: string; refreshing: boolean; solo?: number;
  triptych: boolean; selected: number; target: string; owner: number;
  map: RefObject<MapCanvas | null>; linkedMaps: RefObject<MapCanvas[]>;
  canvasRef: RefObject<HTMLCanvasElement | null>; linkedCanvases: RefObject<(HTMLCanvasElement | null)[]>;
  scene: RefObject<ReturnType<typeof import("./scene").scene> | null>;
  sceneCanvas: RefObject<HTMLCanvasElement | null>; sceneFrame?: MapQuery;
  sectionTime?: number; displayedSection?: MapData | null; markedLine: MapQuery["line"];
  storm: ReturnType<typeof useTracking>; parcels: ReturnType<typeof useParcels>;
  parcelFrame: (index: number) => { ti: number } | undefined;
  samples: Parameters<typeof soundingsView>[1]; soundingOptions: Parameters<typeof soundingsView>[2]; charts: Chart[];
  layer: (i: number) => Layer | undefined; levelLabel: (k: Layer["k"]) => string;
  setNotice: (text: string) => void; showStudio: () => void; setSent: Dispatch<SetStateAction<number>>;
}) {
  const [exporting,setExporting]=useState(false);
  const exportIndex=target.startsWith("Map ")?Number(target.slice(4))-1:undefined;
  const [reference,setReference]=useState<{name:string;image:Blob}>();
  const [visibleReference,showReference]=useState(false);
  const imageDisabled=solo!==undefined || !shown || shown!==q || refreshing;
  async function capture(name:string,pin=false) {
    try {
      if(imageDisabled) throw Error("Wait for drawing to finish and exit Solo before capturing.");
      const index=Number(name.slice(4))-1;
      const selector=name==="Layout"?".sounding-split":name==="Section"?".section .slice":
        name==="3D"?".scene":name==="Soundings"?".soundings":name==="Series"?".tile .regional-plots":
        '.map[data-panel="'+index+'"]';
      const view=document.querySelector<HTMLElement>(selector);
      if(!view?.offsetWidth || !view.offsetHeight || getComputedStyle(view).visibility==="hidden") throw Error("Open or restore "+name+" before capturing it.");
      if(view.contains(sceneCanvas.current) && sceneCanvas.current?.offsetWidth) {
        if(sceneFrame!==shown) throw Error("Wait for the 3D view to finish drawing.");
        scene.current?.draw();
      }
      const data=name.startsWith("Map ")?(index?linkedMaps.current[index-1]:map.current)?.data:undefined;
      if(name.startsWith("Map ") && !data) throw Error("No matching output for this map.");
      const time=data?.t??(name==="Section"?sectionTime:shown.t);
      const caption=(name==="Section" && q.section?name+" · "+q.section:name)+" · "+(data?.time_label??run.time_labels[time??shown.t]);
      const image=await snapshot(view);
      if(pin) {
        setReference({name:caption,image});
        showReference(true);
      } else download(name+"-"+time+".png",image);
    } catch(e) {setNotice("Could not capture "+name+". "+String(e));}
  }
  const figureReason=(index:number)=>{
    const query=panelQuery(q,index);
    if(!run.z) return "Figures needs data on a grid. Regrid the volumes under Radar sweeps first.";
    if(panels(q)[index-1]?.folder) return "Figures needs a map from the open dataset.";
    if(!layer(index)) return "No displayed output for this map.";
    return figureBlocker(query);
  };
  const figureDisabled=(index:number)=>{
    const frame=parcelFrame(index);
    return imageDisabled || !!figureReason(index) ||
      (!!frame && (!!parcels.preview || (!!q.parcels && (!parcels.data || frame.ti<0))));
  };
  /** The parcel sets drawn at this place of the parcels' own times. */
  const shownParcels=(ti:number)=>parcels.data && ti>=0 ?
    parcelLayers(parcels.active,parcels.compared.map(i=>q.parcels!.sets[i]),parcels.data.times[ti]):[];
  const stormAt=(i:number)=>({name:"Storm "+(i+1),track:storm.storms[i]?.current??{}});
  function mapView(index:number) {
    const source=index?linkedMaps.current[index-1]:map.current;
    if(!source?.data || figureDisabled(index)) throw Error(figureReason(index)??"Wait for the map to finish drawing.");
    const query=panelQuery(q,index);
    const [first,...compared]=shownParcels(parcelFrame(index)?.ti??-1);
    return {...mapTransfer(run.source,source.data,source.view,query.wind,undefined,contourList(query).map(c=>c.style),query),
      kind:"map",parcels:first,compared,track:stormTrack(stormAt((index?panels(q)[index-1]?.storm:q.primaryStorm)??storm.index))};
  }
  /** What a view shows now, for Figures; an Error says why it cannot be sent. */
  function viewOf(name:string,plot=0) {
    if(name.startsWith("Map ")) return mapView(Number(name.slice(4))-1);
    if(imageDisabled) throw Error("Wait for drawing to finish and exit Solo before sending.");
    const at=(t:number,which=storm.index)=>({t,time:run.times[t],track:stormTrack(stormAt(which))});
    if(name==="Section") {
      const data=displayedSection;
      if(!data?.section || !markedLine || data.t!==sectionTime) throw Error("Wait for the section to finish drawing.");
      return sendSection(at(data.t,(owner?panels(q)[owner-1]?.storm:q.primaryStorm)??storm.index),data,markedLine,q);
    }
    if(name==="Soundings") return soundingsView(at(shown.t),samples,soundingOptions);
    if(name==="Series") return plotsView(at(shown.t),plotChoices(charts)[plot]?.charts??[]);
    if(name==="Parcels") return {kind:"parcels",...at(shown.t),parcels:shownParcels(parcels.ti)};
    if(!scene.current || sceneFrame!==shown) throw Error("Open the 3D view and wait for it to finish drawing.");
    return sceneView(at(shown.t,q.primaryStorm??storm.index),q,scene.current.camera(),shownParcels(parcels.ti));
  }
  /** The 3D view for a new 3D panel in Figures; none while it is closed or drawing. */
  const sceneNow=()=>{
    try {return {source:run.source,view:viewOf("3D")};} catch {return undefined;}
  };
  const sendView=async (name:string,to:SendTo,rev?:number,plot=0)=>
    send<Figure>("send",{source:run.source,name,to,rev,view:viewOf(name,plot)});
  async function toFigures(name:string,to:SendTo,rev?:number,plot=0) {
    try {await sendView(name,to,rev,plot);showStudio();} catch(e) {setNotice(String(e));setSent(n=>n+1);}
  }
  async function saveFigure(index:number) {
    try {
      const frame=mapView(index);
      const response = await fetch("api/figure", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(frame),
      });
      if (!response.ok) {
        const { detail } = await response.json();
        throw new Error(typeof detail === "string" ? detail : "Check the map range and contour levels.");
      }
      download("map-" + frame.t + ".json", await response.blob());
    } catch (e) {
      setNotice(String(e));
    }
  }

  async function exportEnsemble() {
    if(!shown?.ensemble || exporting) return;
    setExporting(true);
    setNotice("");
    try {
      const response=await fetch(ensembleUrl(shown,run.source),{cache:"no-store"});
      if(!response.ok) {
        const error=await response.json().catch(()=>null);
        throw Error(typeof error?.detail==="string"?error.detail:"Could not export ensemble map");
      }
      download("ensemble-"+shown.ensemble.stat+"-"+shown.t+".nc",await response.blob());
    } catch(e) {setNotice(String(e));}
    finally {setExporting(false);}
  }

  function pairTitle(index:number) {
    const pair=map.current?.data?.pair, match=shown?.comparison;
    if(!pair || !match || !shown) return "";
    const a=shownLabel, b=pair.time_label;
    const alignment=map.current?.data?.alignment;
    return [`A · ${run.name} · ${a}`,`B · ${match.run.name} · ${b}`,
      `${match.percent?"100 × (A − B) / B":"A − B"} · ${a} / ${b}`][index]+(index && alignment?" · "+alignment:"");
  }
  const exportMap = () => {
    if (!shown) return;
    const link = document.createElement("a");
    const index=triptych?0:exportIndex??selected;
    const displayedMap=index?linkedMaps.current[index-1]:map.current;
    let canvas=(index?linkedCanvases.current[index-1]:canvasRef.current)!;
    if(!displayedMap?.data || !canvas) return;
    link.download = "map-" + displayedMap.data.t + ".png";
    if(shown.comparison?.triptych)
      canvas=triptychImage([canvas,linkedCanvases.current[0]!,linkedCanvases.current[1]!].map((image,i)=>{
        const fill=layer(i)!;
        return {image,title:pairTitle(i),palette:fill.palette,
          caption:`${fill.field} · ${fill.level_text??(fill.z===null?"column":levelLabel(fill.k))} · ${fill.lo} to ${fill.hi} ${fill.units}`};
      }));
    link.href = canvas.toDataURL();
    link.click();
  };
  return { exportIndex, reference, setReference, visibleReference, showReference, imageDisabled, capture,
    figureReason, figureDisabled, stormAt, sendView, sceneNow, toFigures, saveFigure, exporting, exportEnsemble,
    pairTitle, exportMap };
}
