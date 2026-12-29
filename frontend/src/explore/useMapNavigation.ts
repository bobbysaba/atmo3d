import { useEffect, useEffectEvent, useRef, type Dispatch, type RefObject, type SetStateAction } from "react";
import { type MapQuery, type RunInfo } from "../shared/api";
import { cursorText } from "../shared/geoContext";
import type { HoverStore } from "./hover";
import { partners, type Links } from "./links";
import { paneView, seedBox, wheelFactor, type MapCanvas, type View } from "../shared/map";
import { headLabel, mapProjector, pickHead } from "../shared/parcelData";
import type { useGeography } from "./useGeography";
import { changeLinks, panels } from "./workspace";

/** Pan, zoom and the values under the pointer.  It redraws what is there at once, and asks
 * for the new window (setQ) when the movement settles. */
export function useMapNavigation({
  q, setQ, run, shown, triptych, selected, links, geo, map, linkedMaps, framing, settle, full, paneWindow,
  place, drawSoon, setHover, setViewRevision, previewBox }: {
  q: MapQuery; setQ: Dispatch<SetStateAction<MapQuery>>; run: RunInfo; shown: MapQuery | null; triptych: boolean;
  selected: number; links: Links; geo: ReturnType<typeof useGeography>["geo"];
  map: RefObject<MapCanvas | null>; linkedMaps: RefObject<MapCanvas[]>;
  framing: RefObject<"fit" | "fill" | null>; settle: RefObject<number | undefined>;
  full: (crop?: boolean, el?: HTMLElement) => View; paneWindow: (i: number, v: View) => View;
  place: (moving?: boolean) => MapCanvas[]; drawSoon: (canvases: MapCanvas[]) => void;
  setHover: HoverStore["set"]; setViewRevision: Dispatch<SetStateAction<number>>;
  previewBox: (box: ReturnType<typeof seedBox>) => void;
}) {
  const viewChanged = () => {
    drawSoon(place(true));
    clearTimeout(settle.current);
    settle.current = window.setTimeout(askWindow, 250);
  };
  const windowNow = (): MapQuery["view"] => {
    const v = map.current!.view, f = full();
    const whole = v.x0 <= f.x0 && v.x1 >= f.x1 && v.y0 <= f.y0 && v.y1 >= f.y1;
    return whole ? undefined : [v.x0, v.x1, v.y0, v.y1];
  };
  const askWindow = () => {
    clearTimeout(settle.current);
    settle.current = undefined;
    setQ((p) => ({ ...p, view: windowNow() }));
  };
  // Leaving Fit or Fill changes their buttons, which the app draws.
  const unframe = () => { if (framing.current) { framing.current = null; setViewRevision(n => n + 1); } };
  const drag = useRef<{ x: number; y: number; v: View; first: View; panel:number; offset?:[number,number]; next?:[number,number]; own?:View; moved?:boolean } | null>(null);
  const hoverPanel = useRef(0); // (the map under the pointer: cursor links)
  function drawWindow(index:number,v:View) {
    const list=panels(q);
    const group=linkedMaps.current.filter((_,i)=>i===index-1 || (list[index-1]?.extentGroup && list[i]?.extentGroup));
    for(const canvas of group) canvas.view=paneWindow(linkedMaps.current.indexOf(canvas),v);
    drawSoon(group);
  }
  const ownWindow = (index:number) => !!index && !triptych && !!panels(q)[index-1]?.view;
  const commitOwn = useRef<number[]>([]);
  const keepOwn = (index:number, v:View, wait=250) => {
    const item=panels(q)[index-1], slot=item.extentGroup?0:index;
    clearTimeout(commitOwn.current[slot]);
    commitOwn.current[slot] = window.setTimeout(() => setQ(p => panels(p)[index-1]?.view===item.view ?
      changeLinks(p,index,{...panels(p)[index-1],view:[v.x0,v.x1,v.y0,v.y1]}) : p), wait);
  };

  const boxing = useRef<{ point:[number,number]; x:number; y:number } | null>(null); // (a Shift-drag)
  const eventMap=(e:React.PointerEvent)=>linkedMaps.current[Number(e.currentTarget.getAttribute("data-panel"))-1]??map.current!;
  const onMove = (e: React.PointerEvent) => {
    const m = map.current;
    if (!m) return;
    const r = e.currentTarget.getBoundingClientRect();
    if (boxing.current) {
      setHover(null);
      previewBox(seedBox(boxing.current.point, eventMap(e).toKm(e.clientX - r.left, e.clientY - r.top), run.extent));
      return;
    }
    if (drag.current) {
      setHover(null);
      const d = drag.current, kx = (d.v.x1 - d.v.x0) / r.width, ky = (d.v.y1 - d.v.y0) / r.height;
      const dx = (e.clientX - d.x) * kx, dy = (e.clientY - d.y) * ky;
      if(ownWindow(d.panel)) {
        d.own={x0:d.v.x0-dx,x1:d.v.x1-dx,y0:d.v.y0+dy,y1:d.v.y1+dy};
        drawWindow(d.panel,d.own);
        return;
      }
      if(d.offset) {
        d.next=[d.offset[0]-dx,d.offset[1]+dy];
        const canvas=eventMap(e);
        canvas.view={x0:d.v.x0-dx,x1:d.v.x1-dx,y0:d.v.y0+dy,y1:d.v.y1+dy};
        drawSoon([canvas]);
        return;
      }
      unframe();
      d.moved = true;
      m.view = { x0: d.first.x0 - dx, x1: d.first.x1 - dx, y0: d.first.y0 + dy, y1: d.first.y1 + dy };
      viewChanged();
      return;
    }
    const [x, y] = eventMap(e).toKm(e.clientX - r.left, e.clientY - r.top);
    const index = Number(e.currentTarget.getAttribute("data-panel"));
    hoverPanel.current = index;
    const p = (index ? linkedMaps.current[index - 1] : m)?.probe(x, y);
    if (!p) { setHover({ x, y, text: "" }); return; }
    if(shown?.comparison?.triptych && linkedMaps.current.length===2) {
      const labels=["A","B",shown.comparison.percent?"Change":"A − B"];
      const values=[m,...linkedMaps.current].map((canvas,i)=>{
        const sample=canvas.probe(x,y)?.values[0];
        if(!sample || !Number.isFinite(sample.value)) return labels[i]+" —";
        return labels[i]+" "+Number(sample.value.toPrecision(6))+" "+sample.layer.units;
      });
      setHover({x,y,text:`cell ${p.i}, ${p.j} · ${shown.fill} · ${values.join(" · ")}`});
      return;
    }
    const read = (values: typeof p.values) => values.map(({ layer, value, count }) =>
      `${layer.analysis?layer.label:layer.field} ${Number.isNaN(value) ? "—" : value.toFixed(layer.digits ?? 2)} ${layer.units}${count===undefined?"":" (n="+count+")"}`).join("   ");
    // The other maps on this cursor, at the same place.
    const same = partners(links, "cursor", String(index)).map(Number).map(i => ({ i, at: (i ? linkedMaps.current[i - 1] : m)?.probe(x, y) })).filter(o => o.at);
    const vals = same.length ? [{ i: index, at: p }, ...same].sort((a, b) => a.i - b.i).map(o => `Map ${o.i + 1}: ${read(o.at!.values)}`).join("  |  ") : read(p.values);
    const cell = p.stride > 1 ? `cell ${p.i}, ${p.j} (every ${p.stride})` : `cell ${p.i}, ${p.j}`;
    const place = geo.data?.supported ? cursorText(geo.data, x, y) : "";
    const hovered=eventMap(e), heads=hovered.parcels;
    const near = heads ? pickHead(heads.heads, mapProjector(hovered.view, r.width, r.height), e.clientX - r.left, e.clientY - r.top, 6) : -1;
    const who = near >= 0 ? "   " + headLabel(heads!, near, q.parcels?.sets.map(s => s.name) ?? []) : "";
    const z=p.values[0]?.layer.z??undefined;
    setHover({ x, y,z, text: `${cell}${z===undefined?"":" · z "+z.toFixed(2)+" km"}   ${vals}${who}${place ? "   " + place : ""}` });
  };
  const panelGroup=useRef<HTMLDivElement>(null);
  const onWheel=useEffectEvent((e:WheelEvent)=>{
    const panel=e.target instanceof Element && e.target.closest<HTMLElement>(".map");
    if(!panel || !map.current || !e.deltaY)return;
    e.preventDefault();
    const r=panel.getBoundingClientRect(),v=map.current.view;
    const index=Number(panel.getAttribute("data-panel"));
    if(ownWindow(index)) {
      const canvas=linkedMaps.current[index-1], w=canvas?.view, f=wheelFactor(e.deltaY,e.deltaMode,e.ctrlKey);
      if(!canvas || !w) return;
      const x=w.x0+(e.clientX-r.left)/r.width*(w.x1-w.x0), y=w.y1-(e.clientY-r.top)/r.height*(w.y1-w.y0);
      canvas.view={x0:x+(w.x0-x)*f,x1:x+(w.x1-x)*f,y0:y+(w.y0-y)*f,y1:y+(w.y1-y)*f};
      drawWindow(index,canvas.view); setHover(null); keepOwn(index,canvas.view);
      return;
    }
    // The point under the pointer stays put, measured from the pane's centre (storm offsets move that).
    const w=(index?linkedMaps.current[index-1]:map.current)?.view??v;
    const x=(v.x0+v.x1)/2+((e.clientX-r.left)/r.width-.5)*(w.x1-w.x0);
    const y=(v.y0+v.y1)/2-((e.clientY-r.top)/r.height-.5)*(w.y1-w.y0);
    zoom(wheelFactor(e.deltaY,e.deltaMode,e.ctrlKey),x,y);
  });
  useEffect(()=>{
    const group=panelGroup.current!;
    // React's passive wheel listener cannot stop browser page zoom.
    const handle=(e:WheelEvent)=>onWheel(e);
    group.addEventListener("wheel",handle,{passive:false});
    return ()=>group.removeEventListener("wheel",handle);
  },[]);
  function navigate(f:number,crop=false,index=selected) {
    const canvas=linkedMaps.current[index-1];
    if(!ownWindow(index) || !canvas) return f?zoom(f):fit(crop);
    const v=canvas.view, x=(v.x0+v.x1)/2, y=(v.y0+v.y1)/2;
    canvas.view=f?{x0:x+(v.x0-x)*f,x1:x+(v.x1-x)*f,y0:y+(v.y0-y)*f,y1:y+(v.y1-y)*f}
      :full(crop,panelGroup.current?.querySelector<HTMLElement>('[data-panel="'+index+'"]')??undefined);
    drawWindow(index,canvas.view);keepOwn(index,canvas.view);
  }
  /** Zoom map `index` to a box on it (km), as Shift-drag asks. */
  function zoomBox(index:number,[a,b,c,d]:RunInfo["extent"]) {
    const seen=(index?linkedMaps.current[index-1]:map.current!).view, own=ownWindow(index);
    const canvas=own?linkedMaps.current[index-1]:map.current!, v=canvas.view;
    // The box as far from map 1's centre as from this pane's, so storm offsets move together.
    const dx=(v.x0+v.x1-seen.x0-seen.x1)/2, dy=(v.y0+v.y1-seen.y0-seen.y1)/2;
    if(!own) unframe();
    canvas.view=paneView({x0:a+dx,x1:b+dx,y0:c+dy,y1:d+dy},canvas.canvas.clientWidth,canvas.canvas.clientHeight,run.extent);
    if(own) {drawWindow(index,canvas.view);keepOwn(index,canvas.view);}
    else viewChanged();
  }
  function zoom(f:number,cx?:number,cy?:number){
    const m=map.current!;
    const v=m.view,x=cx??(v.x0+v.x1)/2,y=cy??(v.y0+v.y1)/2;
    const span=(v.x1-v.x0)*f, fullView=full();
    const width=fullView.x1-fullView.x0;
    if(!(span>width*1e-6 && span<width*100))return;
    setHover(null);
    unframe();
    m.view = { x0: x + (v.x0 - x) * f, x1: x + (v.x1 - x) * f, y0: y + (v.y0 - y) * f, y1: y + (v.y1 - y) * f };
    viewChanged();
  };
  const fit = (crop = false) => { framing.current = crop ? "fill" : "fit"; map.current!.view = full(crop); setViewRevision(n => n + 1); viewChanged(); };
  return { drag, boxing, commitOwn, hoverPanel, panelGroup, eventMap, onMove, viewChanged, windowNow, askWindow,
    keepOwn, navigate, zoomBox, fit };
}
