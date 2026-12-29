import type { Layer, MapData, MapQuery, RunInfo } from "../shared/api";
import { panelTime, panelTiming, trackedWind, usesMotion, windList } from "../shared/api";
import type { Level as LevelValue } from "../shared/level";
import { KEY_PX, WIND_COLOR } from "../shared/wind";
import { Follow } from "./MapMarks";
import type { usePointing } from "./mapPointer";
import type { useParcels } from "./Parcels";
import type { Track, useTracking } from "./Tracking";
import type { Canvases } from "./useMapCanvases";
import { contourList, panels } from "./workspace";

/** What a map shows, in words on it: its time, fields and levels, and why something is not drawn.
 * frame: the query the maps were drawn for; panelState: this map's; solo: the only fill shown on it. */
export function MapBadge({
  linked, run, q, shown, shownLabel, frame, triptych, nt, canvases, layer, levelLabel, pending, err, separateMaps, waiting, stage,
  owner, sectionTime, section, sampling, storm, parcels, track, drawnTime, motion, panelState, drawnPanel, requestedFolder,
  comparisonOnly, parcelView, pairTitle, solo }: {
  linked: number; run: RunInfo; q: MapQuery; shown: MapQuery | null; shownLabel?: string; frame: MapQuery | null; triptych: boolean;
  nt: number; canvases: Canvases; layer: (i: number) => Layer | undefined; levelLabel: (k: LevelValue) => string;
  pending: boolean; err: string; separateMaps: boolean; waiting: number[]; stage: string; owner: number; sectionTime?: number;
  section: boolean; sampling: ReturnType<typeof usePointing>["sampling"]; storm: ReturnType<typeof useTracking>;
  parcels: ReturnType<typeof useParcels>; track: Track; drawnTime: number; motion?: [number, number] | false | null;
  panelState?: MapQuery; drawnPanel?: MapData | null; requestedFolder?: string; comparisonOnly: boolean;
  parcelView: ReturnType<ReturnType<typeof useParcels>["frameAt"]> | undefined; pairTitle: (index: number) => string; solo?: number;
}) {
  const {map,linkedMaps,displayed,drawnQueries,moves}=canvases, drawnFolder=drawnPanel?.panel_folder, previewing=solo!==undefined;
  const column = map.current?.fill()?.analysis ? map.current.fill()?.z===null : run.fields.find(f => f.name === map.current?.fill()?.field)?.ndim === 2;
  const fillLabel = frame && (frame.analysis || frame.comparison || frame.ensemble ? map.current?.fill()?.label : frame.fill) + " " + (map.current?.fill()?.level_text ?? (column ? "column" : levelLabel(frame.fk)));
  const contourText = (l: Layer) => l.field + " " + (run.fields.find(f => f.name === l.field)?.ndim === 2 ? "column" : l.level_text ?? levelLabel(l.k));
  const contourLabel = frame?.contour && contourList(frame).map((c,i)=>c.field+" "+(map.current?.data?.layers.filter(l=>l.kind==="contour")[i]?.level_text ?? levelLabel(c.k))).join(" · ");
  const vectorOf=(w:{vector?:string})=>w.vector?run.vectors?.find(v=>v.key===w.vector):undefined;
  // What a linked map shows in time, beside its badge.
  function panelLink(linked:number) {
    const drawn=drawnQueries.current[linked]??q;
    const item=panels(drawn)[linked-1];
    if(!item || (item.dt===undefined && item.hold===undefined)) return null;
    const pt=panelTime(item,drawn.t,nt);
    return <div className="link-note">{item.hold!==undefined?(item.timeGroup?"Group B · ":"Frozen · ")+run.time_labels[item.hold]+" · excluded from playback":
      (item.dt!>0?"+":"")+item.dt+" outputs"+(pt===undefined?" · no output at this offset":"")}</div>;
  }
  return (
    <div className="badge">
      {linked>0 && !triptych && shown && panelLink(linked)}
      {(drawnFolder || (!layer(linked) && requestedFolder)) &&
        <div style={{overflowWrap:"anywhere"}}>{drawnFolder??requestedFolder}</div>}
      {run.view_note && !drawnFolder && !requestedFolder && <div>{run.view_note[0].toUpperCase()+run.view_note.slice(1)}</div>}
      {drawnFolder && drawnPanel && <div>{panelTiming(drawnPanel)}</div>}
      {shown && layer(linked) ? [shown.comparison?.triptych?pairTitle(linked):linked?linkedMaps.current[linked-1]?.data?.time_label??shownLabel:shownLabel, previewing?"Solo fill · "+layer(solo)?.field+" · "+(layer(solo)?.level_text??"column"):linked
        ? (layer(linked)!.analysis?layer(linked)!.label:layer(linked)!.field) + " " + (run.fields.find(f => f.name === layer(linked)!.field)?.ndim === 2
          ? "column" : layer(linked)!.level_text ?? levelLabel(layer(linked)!.k))
        : fillLabel, linked?linkedMaps.current[linked-1]?.data?.layers.filter(l=>l.kind==="contour").map(contourText).join(" · "):contourLabel].filter(Boolean).join(" · ") : requestedFolder && !pending && !err?"No matching output":"loading"}
      {!linked && !previewing && frame?.analysis?.reduce && <div>Swath · {frame.analysis.reduce.op} · {run.time_labels[run.times.indexOf(frame.analysis.reduce.t0)]} – {run.time_labels[run.times.indexOf(frame.analysis.reduce.t1)]} · stride {frame.analysis.reduce.every}</div>}
      {!previewing && panelState?.overlays?.map((o,i)=>!o.hidden && <div key={i}>
        + {o.field} · {run.fields.find(f=>f.name===o.field)?.ndim===2?"column":levelLabel(o.k)} · {Math.round(o.opacity*100)}%
      </div>)}
      {panelState?.mode==="linked" && run.track_metrics && storm.storms.some(s=>Object.keys(s.current).length) && <div>{drawnFolder?"Open run · ":""}Storm {(linked?(panels(panelState)[linked-1]?.storm??displayed.current.active):displayed.current.index)+1}
        {!track[drawnTime] && " · no fix"}</div>}
      {q.line && owner===linked && sectionTime===undefined && <div>Section hidden · choose a map with an open-run output</div>}
      {sectionTime!==undefined && shown?.relative?.panel===linked && !section && <div>Section hidden · missing fix or outside grid</div>}
      {!comparisonOnly && panelState && usesMotion(panelState) && <div role="status">{motion?
        "Tracked ground u, v · "+motion.map(v=>v.toFixed(1)).join(", ")+" m/s":
        trackedWind(panelState)?"Storm-relative winds hidden · no tracked motion at this time":"No tracked motion at this time"}</div>}
      {!comparisonOnly && panelState && windList(panelState).map((w,i)=>(w.frame!=="storm" || motion) && <div key={i}><span style={{color:w.color??WIND_COLOR}} aria-hidden>➜ </span>{vectorOf(w)?.label??w.frame+"-relative"} · {levelLabel(w.k)} · {
        w.style==="arrows" ? <Follow moves={moves}>{()=>KEY_PX+" px = "+((linked?linkedMaps.current[linked-1]:map.current)?.windKeys[i]??"…")+" "+(vectorOf(w)?.units??"m/s")}</Follow> : w.style==="barbs" ? "barbs (kt)" : "streamlines"}</div>)}
      {!comparisonOnly && sampling==="track" && <div>Click or drag to place Storm {storm.index+1} · Esc cancels</div>}
      {!comparisonOnly && parcels.pick && <div>Click near a feature to select parcels · Esc cancels</div>}
      {parcelView && parcels.data && <div>{parcels.preview?"Preview":parcels.active?.name} · {parcelView.ti<0?"Before first sample":
        "parcels "+parcels.data.times[parcelView.ti]+" s · "+(parcelView.geometry?.heads.length??0)/3+" visible"}</div>}
      {pending && shown && (separateMaps?waiting.includes(linked):!err) && <span className="pending"> · loading {run.time_labels[linked && !triptych && panels(q)[linked-1]?panelTime(panels(q)[linked-1],q.t,nt)??q.t:q.t]} {stage}…</span>}
    </div>
  );
}
