import type { Dispatch, ReactNode, RefObject, SetStateAction } from "react";
import type { Contour, Layer, MapQuery, RunInfo } from "../shared/api";
import { duplicateFill, Layers, WindCards } from "../shared/Layers";
import type { Level as LevelValue } from "../shared/level";
import type { Copied, Target } from "./AlsoShow";
import { Geography } from "./Geography";
import type { LayerGroup } from "./layerGroups";
import { ContourCards, LayerGroupsCard, MapLinks } from "./LayersSection";
import { ComparisonCard, EnsembleCard } from "./Matching";
import type { Prefs } from "./Preferences";
import type { useTracking } from "./Tracking";
import type { Investigation } from "./useInvestigation";
import type { Canvases } from "./useMapCanvases";
import { changeLinks, panels, type Workspace } from "./workspace";

/** The inspector's card of the selected map: its fills, contours, vectors and links, and what all maps share. */
export function LayersCard({
  run, q, setQ, ws, selected, currentMap, updateMap, triptych, part, linkTab, frames, contours, contourLines, setContours, alsoShow,
  canvases, storm, linkSummary, prefs, investigation, region, shown, refreshing, updateEnsemble, applyAlignment, decisions,
  exporting, exportEnsemble, scaleControls, soloButton, setSolo, setNotice, levelLabel, flat, reveal, side, groups, keepGroups,
  fillControls }: {
  run: RunInfo; q: MapQuery; setQ: Dispatch<SetStateAction<MapQuery>>; ws: Workspace; selected: number; currentMap: MapQuery;
  updateMap: (next: MapQuery) => void; triptych: boolean; part: string; linkTab: boolean; frames?: string[];
  contours: RunInfo["fields"]; contourLines: Contour[]; setContours: (list: Contour[]) => void;
  alsoShow: (from: Target, layer: Copied) => ReactNode; canvases: Canvases; storm: ReturnType<typeof useTracking>;
  linkSummary: (index: number) => string; prefs: Prefs; investigation: Investigation; region: RunInfo["extent"] | undefined;
  shown: MapQuery | null; refreshing: boolean; updateEnsemble: (change: Partial<NonNullable<MapQuery["ensemble"]>>) => void;
  applyAlignment: (alignment?: string, trackSummary?: string[]) => void; decisions: Layer["decisions"]; exporting: boolean;
  exportEnsemble: () => void; scaleControls: (i: number) => ReactNode; soloButton: (i: number) => ReactNode;
  setSolo: (i?: number) => void; setNotice: (text: string) => void; levelLabel: (k: LevelValue) => string; flat: boolean;
  reveal: (card: string) => void; side: RefObject<HTMLElement | null>; groups: LayerGroup[];
  keepGroups: (groups: LayerGroup[]) => void; fillControls: ReactNode; // (its field and level)
}) {
  const {linkedMaps,settle,grid,redraw,geo,geoStyle,styleGeography,retryGeography}=canvases;
  const {setDockedLegends,setSeparateLegends}=investigation, {dockedLegends,separateLegends}=investigation.state;
  const comparison=q.comparison, ens=q.ensemble;
  return (
    <div className="layer-group">
    <div className="layer-title"><strong>Map {selected+1}</strong>
      <button onClick={()=>side.current?.querySelectorAll<HTMLDetailsElement>(".layer-card").forEach(el=>el.open=false)}>Collapse all</button>
    </div>
    <div className="part" hidden={part!=="fill"}>
    {ens && <EnsembleCard run={run} ens={ens} units={run.fields.find(f=>f.name===q.fill)?.units} region={region}
      decisions={decisions} update={updateEnsemble} align={applyAlignment} exporting={exporting}
      canExport={shown===q && !refreshing} exportGrid={exportEnsemble} end={()=>setQ({...q,ensemble:undefined,bounds:undefined,cmap:undefined,log:undefined})}/>}
    {comparison && <ComparisonCard run={run} q={{...q,comparison}} setQ={setQ} changeScale={triptych && scaleControls(2)}
      stopPan={()=>clearTimeout(settle.current)}/>}
    {currentMap.analysis&&!comparison&&!ens&&<button className="swath-link" onClick={()=>reveal(".analysis")}>
      {currentMap.analysis.reduce?"Edit swath · "+currentMap.analysis.reduce.op:"Edit expression"}</button>}
    <details className="layer-card" open><summary>Base fill · {currentMap.fill} {!flat&&levelLabel(currentMap.fk)}</summary>
    <div className="layer">
      {fillControls}
      {triptych && "Shared A and B scale "}{scaleControls(selected)}
      {soloButton(selected)}
      {!ens&&!comparison&&!currentMap.analysis&&<button disabled={(currentMap.overlays?.length??0)>=5}
        onClick={()=>updateMap({...currentMap,overlays:duplicateFill(currentMap.overlays??[],{field:currentMap.fill,k:currentMap.fk,bounds:currentMap.bounds,cmap:currentMap.cmap,log:currentMap.log,opacity:1,hidden:false},0)})}>Duplicate</button>}
      <label title="Draw this map's fills as filled-contour bands between the range ends instead of native cells"><input type="checkbox"
        checked={!!currentMap.bands} onChange={e=>updateMap({...currentMap,bands:e.target.checked?15:undefined})}/>Filled contours</label>
      {!!currentMap.bands && <select aria-label="Filled-contour bands" value={currentMap.bands}
        onChange={e=>updateMap({...currentMap,bands:Number(e.target.value)})}>
        {[...new Set([5,10,15,20,25,30,35,40,currentMap.bands])].sort((a,b)=>a-b).map(n=><option key={n} value={n}>{n} bands</option>)}</select>}
    </div></details>
    <Layers key={ws.selected} run={{...run,wind_frames:frames}} q={currentMap} update={updateMap} range={scaleControls} preview={soloButton}/>
    </div>
    <div className="part" hidden={part!=="contours"}>
    <ContourCards run={run} fields={contours} lines={contourLines} map={currentMap} set={setContours}
      levelLabel={levelLabel} cardKey={ws.selected} also={(contour,others)=>alsoShow(selected,{contour,others})}/>
    </div>
    <div className="part" hidden={part!=="wind"}>
    <WindCards key={ws.selected} run={{...run,wind_frames:frames}} q={currentMap} update={updateMap}
      also={(wind,others)=>alsoShow(selected,{wind,others})}/>
    </div>
    <div className="part" hidden={part!=="links"}>
    {!selected && linkTab && <label>Follows<select aria-label="Map 1 storm" value={q.primaryStorm??""}
        onChange={e=>setQ({...q,primaryStorm:e.target.value===""?undefined:Number(e.target.value)})}>
        <option value="">Active storm</option>
        {storm.storms.map((_,j)=><option key={j} value={j}>Storm {j+1}</option>)}
      </select></label>}
    {selected>0 && panels(q)[selected-1] && <MapLinks key={selected} index={selected} item={panels(q)[selected-1]} run={run}
      storms={storm.storms.length} displayed={linkedMaps.current[selected-1]?.data?.t} triptych={triptych} summary={linkSummary(selected)}
      ownView={()=>{const v=linkedMaps.current[selected-1]?.view;return v && [v.x0,v.x1,v.y0,v.y1];}}
      change={item=>setQ(changeLinks(q,selected,item))}/>}
    </div>
    <LayerGroupsCard groups={groups} keep={keepGroups} run={run} map={currentMap} matching={!!comparison || !!ens}
      apply={next=>{setNotice("");setSolo(undefined);updateMap(next);}} notice={setNotice}/>
    <details className="layer-card"><summary>All maps</summary>
      <label><input type="checkbox" checked={dockedLegends} onChange={e=>setDockedLegends(e.target.checked)}/>Dock colourbars on the right</label>
      <label><input type="checkbox" checked={!separateLegends} onChange={e=>setSeparateLegends(!e.target.checked)}/>Share matching colourbars</label>
      <small>Use the T tool to place a label. Select its item below the maps to edit it.</small>
      <label><input ref={grid} type="checkbox" defaultChecked={prefs.grid} onChange={redraw}/>Coordinate grid (km)</label>
      {(geo.data?.supported || geo.error) && <details className="layer-card"><summary>Geography</summary>
        <Geography geo={geo.data??null} error={geo.error} retry={retryGeography} style={geoStyle} change={styleGeography}/>
      </details>}
    </details>
    </div>
  );
}
