import type { Dispatch, RefObject, SetStateAction } from "react";
import { DEMO_WHY, isDemo, type MapQuery, type Panel, type RunInfo } from "../shared/api";
import { Datasets } from "./Datasets";
import { redo, undo } from "./history";
import { LAYERS, sectionOf } from "./inspectorCards";
import { resetPosition } from "./Shell";
import type { Track } from "./Tracking";
import type { usePointing } from "./mapPointer";
import type { useLiveSource } from "./useLiveSource";
import type { Canvases } from "./useMapCanvases";
import type { useSessionFiles } from "./useSessionFiles";
import type { useUndo } from "./useUndo";
import { defaultSectionView, layoutPreset, presetOf, PRESETS, resetWorkspace, sectionOutput, type Preset, type SectionView,
  type Workspace } from "./workspace";

/** The bar across the top: the dataset, the layout, undo, and what is shown around the maps. */
export function TopBar({
  run, q, setQ, shown, ws, setWs, nt, items, selected, triptych, tracks, line, refreshing, refresh, browse, setBrowse, openDataset,
  resumable, setResumable, loadExplore, canvases, side, focused, inspector, setInspector, clean, hide, dock, pin, resetLayout, reveal,
  selectTool, setMapTab, setSectionView, setSampling, setDrawing, setPlaying, setNotice, can, travel, openHelp, showStudio }: {
  run: RunInfo; q: MapQuery; setQ: (q: MapQuery) => void; shown: MapQuery | null; ws: Workspace; setWs: Dispatch<SetStateAction<Workspace>>;
  nt: number; items: Panel[]; selected: number; triptych: boolean; tracks: Track[]; line: MapQuery["line"];
  refreshing: boolean; browse: boolean; setBrowse: (open: boolean) => void; canvases: Canvases; side: RefObject<HTMLElement | null>;
  focused: string; inspector: boolean; setInspector: (on: boolean) => void; clean: boolean; hide: (on: boolean) => void;
  dock: (left: boolean) => void; pin: (on: boolean) => void; resetLayout: Dispatch<SetStateAction<number>>;
  reveal: (card: string) => void; selectTool: (card: string) => void; setMapTab: (tab: string) => void;
  setSectionView: (view: SectionView) => void; setPlaying: (on: boolean) => void; setNotice: (text: string) => void;
  openHelp: (open: boolean) => void; showStudio: () => void;
} & Pick<ReturnType<typeof useLiveSource>, "refresh" | "openDataset">
  & Pick<ReturnType<typeof useSessionFiles>, "resumable" | "setResumable" | "loadExplore">
  & Pick<ReturnType<typeof usePointing>, "setSampling" | "setDrawing"> & Pick<ReturnType<typeof useUndo>, "can" | "travel">) {
  const {framing,settle}=canvases, comparison=q.comparison, ens=q.ensemble;
  return (
    <div className="bar topbar">
      <span className="brand"><img src={new URL("./atmo3d-helix-navy-128.svg", import.meta.url).href} alt="" width="28" height="28" />atmo3d</span><b>Explore</b>
      <button title={isDemo()?DEMO_WHY:"Make a publication figure"} disabled={isDemo()} onClick={showStudio}>Figures</button>
      <button className="dataset" title={run.path} disabled={refreshing} onClick={() => {
        setPlaying(false); setBrowse(true);
      }}>Datasets · {run.name}</button>
      {browse && <Datasets run={run} close={() => setBrowse(false)} open={openDataset} ensemble={ens} start={ensemble=>{
        selectTool(LAYERS);setMapTab("fill");setInspector(true);side.current?.scrollTo(0,0);
        setQ({...q,analysis:undefined,bounds:undefined,cmap:undefined,log:undefined,comparison:undefined,ensemble});
      }} compare={reference=>{
        selectTool(LAYERS);setMapTab("fill");setInspector(true);side.current?.scrollTo(0,0);
        setQ({...q,analysis:undefined,bounds:undefined,cmap:undefined,log:undefined,ensemble:undefined,comparison:{run:reference,percent:false,
          // (radar times count from each folder's first volume: the same time means nothing across two)
          t:reference.source===run.source?Math.max(0,q.t-1):run.z?undefined:0}});
      }} />}
      <button title={isDemo()?DEMO_WHY:undefined} disabled={refreshing || isDemo()} onClick={refresh}>{refreshing ? "Refreshing…" : "Refresh"}</button>
      {resumable && <span className="resume"><button title="Restore the last view of this dataset in this browser"
        onClick={()=>{void loadExplore(resumable);}}>Resume last view</button>
        <button aria-label="Dismiss resume" onClick={()=>setResumable(null)}>×</button></span>}
      <select aria-label="Layout" title="Number and arrangement of panels. New ones copy the selected map; choose what each shows from View in its header."
        value={triptych?"pair":presetOf(ws)} onChange={e => {
        if(!items[selected]?.folder && sectionOutput(q,selected,nt)===undefined) {
          setNotice("Select a map with an available output before applying a layout preset.");
          return;
        }
        if(items[selected]?.folder) {
          setNotice("Select Map 1 before applying a layout preset to a multi-run workspace.");
          return;
        }
        clearTimeout(settle.current);
        setSampling(false);
        framing.current="fit";
        setDrawing(null);
        const pair=e.target.value==="pair";
        const base={...q,comparison:q.comparison && {...q.comparison,triptych:pair},view:undefined};
        if(pair) { setQ({...base,mode:"map",scene:undefined,sceneBox:undefined,second:undefined,extra:undefined,primaryStorm:undefined,relative:q.relative?.panel?undefined:q.relative}); return; }
        const next=layoutPreset(base,ws,e.target.value as Preset);
        setQ(next.q);setWs(next.w);
      }}>
        {Object.entries(PRESETS).map(([k,label])=><option key={k} value={k}>{label}</option>)}
        {comparison && <option value="pair">A | B | {comparison.percent?"% change":"A − B"}</option>}
        <option value="" disabled hidden>Custom</option>
      </select>
      {q.line && run.track_metrics && <select aria-label="Section follows" value={q.relative?.panel??""}
        disabled={shown!==q} onChange={e=>{
          const panel=Number(e.target.value), fix=tracks[panel][sectionOutput(q,panel,nt)??-1];
          setQ({...q,relative:e.target.value===""?undefined:{panel,origin:q.relative?.origin??[fix.x,fix.y]},
            line:e.target.value===""?line??q.line:q.line});
        }}>
        <option value="">Fixed section</option>
        {tracks.map((track,i)=><option key={i} value={i} disabled={!track[sectionOutput(q,i,nt)??-1]}>Follow map {i+1} storm</option>)}
      </select>}
      <button disabled={!can.undo} title={"Undo"+(can.undo?" the "+can.undo:"")+" (Ctrl+Z)"} aria-label="Undo" onClick={()=>travel(undo)}>↶<span> Undo</span></button>
      <button disabled={!can.redo} title={"Redo"+(can.redo?" the "+can.redo:"")+" (Ctrl+Shift+Z)"} aria-label="Redo" onClick={()=>travel(redo)}>↷<span> Redo</span></button>
      <button onClick={() => {
        side.current?.parentElement?.querySelectorAll<HTMLElement>(".floating").forEach(resetPosition);
        side.current?.style.removeProperty("width");
        side.current?.style.removeProperty("height");
        dock(false);pin(false);hide(false);setSectionView(defaultSectionView);resetLayout(n=>n+1);reveal(".layer-title");
        setWs(resetWorkspace);
      }}>Reset layout</button>
      <button aria-expanded={inspector&&!clean} onClick={() => {
        hide(false);if(inspector&&!clean)setInspector(false);else reveal(sectionOf(focused)==="views"?focused:LAYERS);
      }} title="Settings of the selected view, export and preferences">Inspector</button>
      <button className="visibility" title="Toggle controls (H)" onClick={()=>hide(!clean)}>{clean?"Show controls":"Hide controls"}</button>
      <button title="Keyboard shortcuts, mouse gestures and where each setting is (?)" onClick={()=>openHelp(true)}>? Help</button>
    </div>
  );
}
