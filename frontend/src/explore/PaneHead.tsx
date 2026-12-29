import type { Dispatch, ReactNode, SetStateAction } from "react";
import type { MapQuery } from "../shared/api";
import { paneStyle, type Rect } from "../shared/layoutTree";
import { corner, FULL, targetOf, TILE_EMPTY, TILE_NAMES } from "./exploreStart";
import { CROSS, LAYERS, SCENE, sectionOf } from "./inspectorCards";
import { DragGrip, dropTarget, MoveMenu, type Drop, type DropAt } from "./ViewMove";
import { closePanel, insertId, MAX_PANELS, removeId, splitPanel, tileOf, type Tile, type TileKind, type Workspace } from "./workspace";

/** What a panel shows.  why: the reason it cannot change now. */
export function KindMenu({ id, kind, why, name, ws, offered, setKind }: {
  id: string; kind: TileKind | "map"; why?: string; name: string; ws: Workspace; offered: (kind: TileKind) => boolean;
  setKind: (id: string, kind: TileKind | "map") => void;
}) {
  return <select className="pane-swap pane-kind" value="" disabled={!!why}
    aria-label={"Change what "+name+" shows"} title={why??"Change what this panel shows"}
    onChange={e=>setKind(id,e.target.value as TileKind|"map")}>
    <option value="" disabled hidden>View</option>
    <option value="map" disabled={kind==="map"}>Map</option>
    {(["scene","section","sounding","series"] as const).filter(offered).map(k=>
      <option key={k} value={k} disabled={!!tileOf(ws,k)}>{TILE_NAMES[k]}{k!==kind && tileOf(ws,k)?" · already open":""}</option>)}
  </select>;
}

/** The header of a map's panel.  otherRun: the map is of another run; parcelsHere: it can draw the parcels;
 * blocked: why the map after it cannot lead; others: the views it can move to (move). */
export function PaneHead({
  linked, id, q, setQ, ws, setWs, shown, refreshing, selected, count, views, maximized, movable, rearrangeable, blocked, onMap,
  selectTool, addable, openView, lead, leaveMap, keepLine, hiddenParcels, hideParcels, parcelsHere, otherRun, others, move,
  kindMenu }: {
  linked: number; id: string; q: MapQuery; setQ: Dispatch<SetStateAction<MapQuery>>; ws: Workspace; setWs: Dispatch<SetStateAction<Workspace>>;
  shown: MapQuery | null; refreshing: boolean; selected: number; count: number; views: number; maximized: boolean;
  movable: boolean; rearrangeable: boolean; blocked?: string; onMap: boolean; selectTool: (card: string) => void;
  addable: TileKind[]; openView: (kind: TileKind, id?: string) => void; lead: (index: number) => void;
  leaveMap: (linked: number) => void; keepLine: (linked: number, next: MapQuery) => MapQuery;
  hiddenParcels: string[]; hideParcels: Dispatch<SetStateAction<string[]>>; parcelsHere: boolean; otherRun: boolean;
  others: () => [string, string][]; move: (from: string, target: string, d: Drop) => void;
  kindMenu: (id: string, kind: TileKind | "map", why?: string) => ReactNode;
}) {
  return (
    <div className="pane-head">
      {rearrangeable && <DragGrip id={id} name={"map "+(linked+1)}/>}
      <button className="pane-name" aria-pressed={selected===linked} title="Select for the inspector"
        onClick={()=>{setWs(w=>({...w,selected:id}));if(!onMap)selectTool(LAYERS);}}>Map {linked+1}{!linked && count>1?" · Leader":""}</button>
      {parcelsHere &&
        <button aria-label={`Parcels on map ${linked+1}`} aria-pressed={!hiddenParcels.includes(id)}
          onClick={()=>hideParcels(old=>old.includes(id)?old.filter(key=>key!==id):[...old,id])}>
          {hiddenParcels.includes(id)?"Show parcels":"Hide parcels"}</button>}
      {count>1 && kindMenu(id,"map",!linked && (blocked ?? (shown!==q?"Wait for the map to load.":undefined)) || undefined)}
      {linked>0 && selected===linked && !otherRun && !q.comparison && !q.ensemble &&
        <button disabled={shown!==q || refreshing} onClick={()=>lead(linked)}
          title="Make this Map 1. Its output drives playback and 3D, and its window becomes the shared extent.">
          Make leader</button>}
      {views<MAX_PANELS && (["row","column"] as const).map(dir=><button key={dir}
        title={dir==="row"?"Split right · duplicate this map":"Split below · duplicate this map"}
        aria-label={`Split map ${linked+1} ${dir==="row"?"right":"below"}`} onClick={()=>{
          setQ(p=>splitPanel(p,linked));setWs(w=>insertId(w,linked,dir));
        }}>{dir==="row"?"◫":"⊟"}</button>)}
      {rearrangeable && <MoveMenu id={id} label={`Swap or move map ${linked+1}`} others={others()}
        apply={(target,d)=>move(id,target,d)}/>}
      {movable && views===2 && <button title={ws.dir==="row"?"Stack the maps":"Place the maps side by side"}
        aria-label={ws.dir==="row"?"Stack the maps":"Place the maps side by side"}
        onClick={()=>setWs(w=>({...w,dir:w.dir==="row"?"column":"row",tree:undefined}))}>{ws.dir==="row"?"⇅":"⇆"}</button>}
      {views<MAX_PANELS && selected===linked && addable.length>0 && <select className="pane-swap" aria-label="Add a view beside the maps"
        title="Add a cross-section, soundings or series view" value="" onChange={e=>openView(e.target.value as TileKind,id)}>
        <option value="">＋</option>
        {addable.map(kind=><option key={kind} value={kind}>Add {TILE_NAMES[kind].toLowerCase()} view</option>)}
      </select>}
      {views>1 && <button aria-pressed={maximized} title={maximized?"Restore the layout":"Maximize this map"}
        aria-label={(maximized?"Restore":"Maximize")+" map "+(linked+1)}
        onClick={()=>setWs(w=>({...w,selected:id,full:maximized?undefined:id}))}>{maximized?"Restore":"⤢"}</button>}
      {count>1 && <button disabled={!linked && (!!blocked || shown!==q)} title={blocked??"Close this map"} aria-label={"Close map "+(linked+1)} onClick={()=>{
        leaveMap(linked);setQ(keepLine(linked,closePanel(q,linked)));setWs(w=>removeId(w,linked));
      }}>×</button>}
    </div>
  );
}

/** A panel that shows the section, soundings, plots or 3D: its header, and the element (host) they are drawn into. */
export function TilePane({
  tile, ws, setWs, rearrangeable, dropAt, setDropAt, focused, setTarget, selectTool, closeScene, closeSoundings, closeSection,
  closeView, line, rect, host, others, move, kindMenu }: {
  tile: Tile; ws: Workspace; setWs: Dispatch<SetStateAction<Workspace>>; rearrangeable: boolean; dropAt: DropAt; setDropAt: (at: DropAt) => void;
  focused: string; setTarget: (view: string) => void; selectTool: (card: string) => void; closeScene: () => void;
  closeSoundings: () => void; closeSection: () => void; closeView: (kind: TileKind) => void;
  line: boolean; rect?: Rect; host: (el: HTMLElement | null) => void; // (line: a section is drawn)
  others: () => [string, string][]; move: (from: string, target: string, d: Drop) => void; kindMenu: ReactNode;
}) {
  const maximized=ws.full===tile.id;
  const drop=dropTarget(tile.id,rearrangeable,dropAt,setDropAt,(from,d)=>move(from,tile.id,d));
  return <div className="pane tile" data-last={corner(rect)} data-full={maximized}
    data-selected={(tile.kind==="scene" && focused===SCENE) || (tile.kind==="section" && focused===CROSS)}
    onPointerDownCapture={()=>{setTarget(targetOf(tile.kind));if(tile.kind==="scene" && sectionOf(focused)==="views") selectTool(SCENE);}}
    style={paneStyle(rect??FULL)} ref={drop.ref}>
    {drop.hint}
    <div className="pane-head">
      {rearrangeable && <DragGrip id={tile.id} name={"the "+TILE_NAMES[tile.kind].toLowerCase()+" view"}/>}
      {tile.kind==="scene" ? <button className="pane-name" aria-pressed={focused===SCENE} title="Select for the inspector"
        onClick={()=>selectTool(SCENE)}>{TILE_NAMES.scene}</button> :
        tile.kind==="section" && line ? <button className="pane-name" aria-pressed={focused===CROSS} title="Select for the inspector"
        onClick={()=>selectTool(CROSS)}>{TILE_NAMES.section}</button> : <span className="pane-name">{TILE_NAMES[tile.kind]}</span>}
      {kindMenu}
      {!ws.full && <MoveMenu id={tile.id} label={"Swap or move the "+TILE_NAMES[tile.kind].toLowerCase()+" view"}
        others={others()} apply={(target,d)=>move(tile.id,target,d)}/>}
      <button aria-pressed={maximized} aria-label={(maximized?"Restore":"Maximize")+" the "+TILE_NAMES[tile.kind].toLowerCase()+" view"}
        onClick={()=>setWs(w=>({...w,full:maximized?undefined:tile.id}))}>{maximized?"Restore":"⤢"}</button>
      <button aria-label={"Close the "+TILE_NAMES[tile.kind].toLowerCase()+" view"} title={tile.kind==="series"?"Close the view (its plots stay in the inspector)":"Close the view"}
        onClick={()=>tile.kind==="scene"?closeScene():tile.kind==="sounding"?closeSoundings():
          tile.kind==="section" && line?closeSection():closeView(tile.kind)}>×</button>
    </div>
    <div className="tile-body" ref={host} data-empty={TILE_EMPTY[tile.kind]}/>
  </div>;
}
