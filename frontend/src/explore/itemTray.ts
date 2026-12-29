import { download, type MapQuery, type RunInfo } from "../shared/api";
import type { MapLabel } from "../shared/map";
import { displayOf, heights } from "../shared/parcelData";
import type { Dispatch, SetStateAction } from "react";
import { SCENE } from "./inspectorCards";
import type { Item } from "./Items";
import type { useParcels } from "./Parcels";
import { downloadChart, type Chart } from "./Regional";
import type { Sample } from "./Soundings";
import type { Investigation } from "./useInvestigation";
import type { TileKind } from "./workspace";

/** What was placed or made on the page, as the row of items below the maps. */
export function itemTray({
  run, q, investigation, samples, colors, plotsState, parcels, reference, setReference, showReference, changeMode, pinSample,
  removeSample, inspect, showSoundings, focusTile, capture, setDraft, editSection, closeSection, closeScene, reveal, plotted,
  setNotice, figureDisabled, saveFigure }: {
  run: RunInfo; q: MapQuery; investigation: Investigation; samples: (Sample & { gap?: string })[]; colors: string[];
  plotsState: [Chart[], Dispatch<SetStateAction<Chart[]>>]; parcels: ReturnType<typeof useParcels>;
  reference?: { name: string; image: Blob }; setReference: (to: undefined) => void; showReference: (on: boolean) => void;
  changeMode: (i: number, mode?: Sample["mode"]) => void; pinSample: (i: number) => void; removeSample: (i: number) => void;
  inspect: () => void; showSoundings: (on: boolean) => void; focusTile: (kind: TileKind) => void;
  capture: (name: string, pin?: boolean) => Promise<void>; setDraft: (draft: { label: MapLabel; t: number }) => void;
  editSection: () => void; closeSection: () => void; closeScene: () => void; reveal: (card: string) => void;
  plotted: boolean; // (the plots have a view of their own)
  setNotice: (text: string) => void; figureDisabled: (index: number) => boolean; saveFigure: (index: number) => Promise<void>;
}): Item[] {
  const {setLabels}=investigation, {labels}=investigation.state;
  const trayItems: Item[] = samples.map((s,i)=>({
    kind:"Sounding", key:[s.t,s.x,s.y,i].join("/"), label:"Sounding #"+(i+1)+" · "+(s.mode??"fixed")+" · "+(s.gap??run.time_labels[s.t]),
    actions:!s.mode?[{label:"Follow time",run:()=>changeMode(i,"live")}]:
      !s.gap && samples.length<4?[{label:"Pin copy",run:()=>pinSample(i)}]:[],
    color:colors[i], remove:()=>removeSample(i),
    focus:()=>{
      inspect(); showSoundings(true); focusTile("sounding");
      requestAnimationFrame(()=>document.querySelectorAll(".soundings .sample-row")[i]?.scrollIntoView({block:"nearest"}));
    }
  }));
  const imageActions=(name:string)=>[
    {label:"Pin image",run:()=>capture(name,true)},{label:"PNG",run:()=>capture(name)}];
  if(reference) trayItems.unshift({
    kind:"Reference",key:"reference",label:"Reference · "+reference.name,color:"#fbbf24",
    focus:()=>showReference(true),remove:()=>setReference(undefined),
    actions:[{label:"PNG",run:()=>download(reference.name+".png",reference.image)}]
  });
  labels.forEach((label,i)=>trayItems.push({
    kind:"Map label",key:String(i),color:"#fff",label:label.text+(label.t===undefined?"":" · "+run.time_labels[label.t]),
    focus:()=>{inspect();setDraft({label,t:q.t});},
    remove:()=>setLabels(labels.filter(p=>p!==label))
  }));
  if (q.line) trayItems.push({
    kind:"Section", key:"line", label:"Cross-section · "+(q.section??"A–B"), color:"#67dfed",
    actions:imageActions("Section"),focus:editSection,
    remove:closeSection
  });
  if (q.scene && q.sceneBox) trayItems.push({
    kind:"Area", key:"scene", label:"3D area", color:"#71e3ec",
    actions:imageActions("3D"),focus:()=>{focusTile("scene");reveal(SCENE);}, remove:closeScene
  });
  plotsState[0].forEach((chart,i)=>trayItems.push({
    kind:"Plot", key:String(chart.id), label:chart.title, color:"var(--cyan)",
    actions:[{label:"CSV",run:()=>downloadChart(run,chart)}],
    remove:()=>plotsState[1](old=>old.filter(c=>c.id!==chart.id)),
    focus:()=>{
      focusTile("series");
      if (!plotted) reveal(".regional");
      requestAnimationFrame(()=>document.querySelectorAll(".regional-plots > section")[i]?.scrollIntoView({block:"nearest"}));
    }
  }));
  const sets=q.parcels;
  sets?.sets.forEach((s,i)=>{
    const color=displayOf(s).color;
    trayItems.push({
      kind:"Parcel set", key:String(i), label:s.name,
      color:color==="height"?"var(--cyan)":heights[color],
      focus:()=>{
        reveal(".parcels");
        if (!parcels.preview && !parcels.busy && i!==sets.active) parcels.commit({...sets,active:i});
      },
      remove:()=>{
        if (parcels.preview || parcels.busy) {reveal(".parcels");setNotice("Finish the parcel preview or wait for loading before removing a set.");return;}
        const rest=sets.sets.filter((_,j)=>j!==i);
        const active=Math.min(rest.length-1,sets.active-Number(i<sets.active));
        parcels.commit(rest.length ? {sets:rest,active} : undefined);
      },
      figure:i===sets.active && !figureDisabled(0) ? ()=>saveFigure(0) : undefined
    });
  });
  return trayItems;
}
