import { useCallback, useEffect, useEffectEvent, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { flushSync } from "react-dom";
import type { MapQuery, RunInfo } from "../shared/api";
import { MapCanvas, paneView, uncovered, type View } from "../shared/map";
import type { HoverStore } from "./hover";
import * as timing from "./timing";
import type { Track } from "./Tracking";
import { useGeography } from "./useGeography";
import { contourList, panelQuery, panels } from "./workspace";

/** The maps on the page: their canvases, the window of each, and drawing them again when a window, a
 * pane's size or the geography changes.  What they show arrives from useFrames. */
export function useMapCanvases({ initial, run, q, triptych, setHover, setRetry, setErr }: {
  initial: RunInfo; run: RunInfo; q: MapQuery; triptych: boolean; setHover: HoverStore["set"];
  setRetry: Dispatch<SetStateAction<number>>; setErr: (text: string) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const map = useRef<MapCanvas | null>(null);
  const linkedMaps = useRef<MapCanvas[]>([]);
  const linkedCanvases = useRef<(HTMLCanvasElement | null)[]>([]);
  const framing = useRef<"fit" | "fill" | null>("fit");
  // (the wait before a new window is asked for, once a pan or zoom settles)
  const settle = useRef<number | undefined>(undefined);
  const drawnQueries=useRef<MapQuery[]>([]);
  const displayed=useRef<{tracks:Track[];line:MapQuery["line"];index:number;active:number;following:boolean;fix?:Track[number];
    centers:([number,number]|undefined)[]}>({tracks:[],line:undefined,index:0,active:0,following:false,centers:[]});

  const full = useCallback((crop = false,el:HTMLElement=boxRef.current!): View => {
    const [x0, x1, y0, y1] = initial.extent;
    const aspect = el.clientWidth / Math.max(el.clientHeight, 1);
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    let w = x1 - x0, h = y1 - y0; // Fit: the whole domain, cells square
    if ((w / h > aspect) !== crop) h = w / aspect; else w = h * aspect;
    return { x0: cx - w / 2, x1: cx + w / 2, y0: cy - h / 2, y1: cy + h / 2 };
  }, [initial]);

  // The same centre and height in map 1's pane, whose shape may have changed since.
  const reshape=(v:View):View=>{
    const {clientWidth:w,clientHeight:h}=boxRef.current!;
    if(!w || !h) return v;
    const half=(v.y1-v.y0)*w/h/2, x=(v.x0+v.x1)/2;
    return {...v,x0:x-half,x1:x+half};
  };

  // A linked map's window: map 1's (or its own) at its pane's shape, so no pane stretches its cells.
  const paneWindow=(i:number,v:View)=>{
    const c=linkedCanvases.current[i];
    return c ? paneView(v,c.clientWidth,c.clientHeight,run.extent) : v;
  };
  const paneBox=(i:number,[x0,x1,y0,y1]:NonNullable<MapQuery["view"]>):NonNullable<MapQuery["view"]>=>{
    const v=paneWindow(i,{x0,x1,y0,y1});
    return [v.x0,v.x1,v.y0,v.y1];
  };

  const grid=useRef<HTMLInputElement>(null);
  const [viewRevision,setViewRevision]=useState(0);
  const [moves]=useState(()=>new Set<()=>void>()); // (what follows the maps while they move: Follow)
  const moved=useRef(new Set<MapCanvas>()); // (maps to draw at the next frame)
  const {geo,geoStyle,styleGeography,retryGeography,geoLayer}=useGeography(run.source);
  // Give every map its window and looks; returns map 1 and the maps that move with it.
  const place = (moving = false, only?:number) => {
    const primary = map.current!, following = [primary];
    primary.geo=geoLayer;
    primary.grid=grid.current?.checked ? run.extent : undefined;
    primary.bands=q.bands??0;
    primary.contourStyles=contourList(q).map(c=>c.style);
    for (const [i,linked] of linkedMaps.current.entries()) {
      if (only !== undefined && only !== i+1) continue;
      const center=displayed.current.centers[i], v=primary.view, own=panels(q)[i]?.view;
      if(moving && own && !triptych) continue;
      const dx=center?center[0]-(v.x0+v.x1)/2:0, dy=center?center[1]-(v.y0+v.y1)/2:0;
      linked.view = paneWindow(i,own && !triptych ? {x0:own[0],x1:own[1],y0:own[2],y1:own[3]} : {x0:v.x0+dx,x1:v.x1+dx,y0:v.y0+dy,y1:v.y1+dy});
      linked.grid=primary.grid;
      linked.geo=primary.geo;
      linked.bands=panelQuery(q,i+1).bands??0;
      linked.contourStyles=contourList(panelQuery(q,i+1)).map(c=>c.style);
      following.push(linked);
    }
    return following;
  };
  const redraw = () => {
    if (!map.current) return;
    moved.current.clear();
    for (const canvas of place()) canvas.draw();
    // The overlays read the canvas views during render, even when hover stays null.
    setViewRevision(n=>n+1);
  };
  // Pan and zoom draw once a frame, however many events arrive, and render only what follows the maps.
  const drawSoon = (canvases: MapCanvas[]) => {
    if (!moved.current.size) requestAnimationFrame(()=>{
      if (!moved.current.size) return; // (a full redraw came first)
      for (const canvas of moved.current) canvas.draw();
      moved.current.clear();
      flushSync(()=>moves.forEach(move=>move()));
    });
    for (const canvas of canvases) moved.current.add(canvas);
  };
  // A pane that grew can show cells its reply left out: ask once more when the resizing stops.
  const regrown = useRef<number | undefined>(undefined);
  const recheck = () => {
    clearTimeout(regrown.current);
    regrown.current = window.setTimeout(() => {
      if ([map.current, ...linkedMaps.current].some(c => c?.data && c.canvas.clientWidth && uncovered(c.data, c.view, run.extent)))
        setRetry(n => n + 1);
    }, 300);
  };
  useEffect(()=>()=>clearTimeout(regrown.current),[]);
  const resized = useEffectEvent(() => { flushSync(()=>{redraw();setHover(null);}); recheck(); }); // (this render's settings)
  useEffect(()=>{redraw();},[geo.data,geoStyle]); // (lines drawn on the client: no refetch)

  useEffect(() => {
    linkedMaps.current = linkedCanvases.current.flatMap(canvas => canvas ? [new MapCanvas(canvas)] : []);
    // Splits and closes keep a zoomed extent; Layout presets set framing to Fit first.
    if (map.current) {
      if (framing.current) map.current.view = full(framing.current === "fill");
      redraw();
    }
    // A linked pane can change shape while map 1's does not (a divider between the others).
    const observer = new ResizeObserver(() => resized());
    for (const canvas of linkedCanvases.current) if (canvas) observer.observe(canvas);
    return () => observer.disconnect();
  }, [q.mode, q.extra?.length, triptych, full]);

  // the map
  useEffect(() => {
    try {
      map.current = new MapCanvas(canvasRef.current!);
      map.current.view = full();
      map.current.draw();
    } catch (e) { setErr(String(e)); }
    const box = boxRef.current!;
    const observer = new ResizeObserver(() => {
      if (!map.current || !box.clientWidth || !box.clientHeight) return;
      map.current.view = framing.current ? full(framing.current === "fill") : reshape(map.current.view);
      resized();
    });
    observer.observe(box);
    timing.ping();
    const id = setInterval(timing.ping, 60_000);
    return () => { observer.disconnect(); clearTimeout(settle.current); moved.current.clear(); clearInterval(id); };
  }, [full]);
  return {canvasRef,boxRef,map,linkedCanvases,linkedMaps,framing,settle,displayed,drawnQueries,full,reshape,paneWindow,paneBox,
    grid,viewRevision,setViewRevision,moves,moved,geo,geoStyle,styleGeography,retryGeography,place,redraw,drawSoon};
}
export type Canvases=ReturnType<typeof useMapCanvases>;
