import {crossings,ends,projection,type Cut,type Probe} from "./transects";
import {heights as bands,type Paths} from "../shared/parcelData";
import {Divider} from "./Split";
import { Legend } from "./Legend";
import { boxOf, kept, panBy, ticks, WHOLE, zoomAt, zoomKey, type PlotWindow } from "./plotZoom";
import type { SectionView } from "./workspace";
import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { palettes, type Bounds, type Field, type MapData, type MapQuery, type SectionHead, type SectionMaskHead, type SectionStyle } from "../shared/api";
import { SECTION_LAYERS as MAX_LAYERS, type Copied } from "./AlsoShow";
import { CONTOUR_STYLE } from "../shared/api";
import { FieldPicker } from "../shared/FieldPicker";
import { MaskEditor } from "../shared/MaskEditor";
import { colours, labelSpots, linear, wheelFactor, type View } from "../shared/map";
import { WIND_COLOR } from "../shared/wind";
import { Grip } from "./Shell";
import type { Part } from "./inspectorCards";
import { Follow } from "./MapMarks";
import { Hovered, type HoverStore } from "./hover";

type Props = {
  cuts:Cut[]; add:()=>void; remove:(i:number)=>void; paths?:Paths;
  planes:boolean; togglePlanes:()=>void; canEdit:boolean;
  placement:SectionView; place:(view:SectionView)=>void;
  pin?:()=>void; unpin:()=>void; maximized:boolean; // (into a panel of its own, and out of it)
  mapCanvas:HTMLCanvasElement|null; view:()=>View; moves:Set<()=>void>; revision:number; hover:HoverStore; // (revision: the map was redrawn)
  unavailable?: boolean; data: MapData; line: NonNullable<MapQuery["line"]>;
  locate: (point: Probe & {text:string} | null) => void;
  fields: Field[]; field: string; choose: (name: string) => void; close: () => void;
  limits?: (bounds: Bounds) => void; stopPlayback: () => void; // (new colour limits from the colourbar)
  style?: SectionStyle; tiled?: boolean; // (inside a workspace tile)
  selected: boolean; select: () => void; edit: () => void; // its settings in the inspector: shown, show if a view's are, open
};

const COLORS = ["#000000", "#ffffff", "#d946ef"];
const value = (v: number, digits = 2) => Number.isFinite(v) ? v.toFixed(digits) : "—";

/** Arrow of length len px at (x, y) pointing (dx, dy), screen y down. */
function arrow(ctx: CanvasRenderingContext2D, x: number, y: number, dx: number, dy: number) {
  const len = Math.hypot(dx, dy);
  if (len < 1) return;
  const ux = dx / len, uy = dy / len, head = Math.min(6, len * 0.4);
  ctx.moveTo(x, y); ctx.lineTo(x + dx, y + dy);
  ctx.lineTo(x + dx - head * (ux - uy * 0.5), y + dy - head * (uy + ux * 0.5));
  ctx.moveTo(x + dx, y + dy);
  ctx.lineTo(x + dx - head * (ux + uy * 0.5), y + dy - head * (uy - ux * 0.5));
}

/** Contours and in-plane vectors in screen pixels over the section (distance × height). */
function drawOverlay(canvas: HTMLCanvasElement, s: SectionHead, distance: Float32Array, heights: Float32Array,line:Props["line"],[left,right,bottom,top]:PlotWindow,paths?:Paths) {
  const dpr = devicePixelRatio || 1, W = canvas.clientWidth, H = canvas.clientHeight;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
  const ctx = canvas.getContext("2d")!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const d1 = distance[distance.length - 1] || 1, z0 = heights[0], z1 = heights[heights.length - 1];
  const px = (d: number) => (d / d1 - left) / (right - left) * W, py = (z: number) => (top - (z - z0) / (z1 - z0 || 1)) / (top - bottom) * H;
  const labels: [number, number, string, string][] = [];
  for (const c of s.contours ?? []) for (const [lines, dash, marks] of
    [[c.pos, [], c.marks.pos], [c.neg, [5, 4], c.marks.neg]] as [Float32Array, number[], [number,number][]][]) {
    if (!lines?.length) continue;
    const n = lines.length / 2;
    ctx.beginPath(); ctx.setLineDash(dash); ctx.strokeStyle = c.color; ctx.lineWidth = 1.3;
    let pen = false;
    for (let i = 0; i < n; i++) {
      const x = lines[i], y = lines[n + i];
      if (x !== x || y !== y) { pen = false; continue; }
      if (pen) ctx.lineTo(px(x), py(y)); else ctx.moveTo(px(x), py(y));
      pen = true;
    }
    ctx.stroke();
    for (const [x, y, text] of labelSpots(lines, marks, px, py, 90)) labels.push([x, y, text, c.color]);
  }
  ctx.setLineDash([]);
  const v = s.vectors;
  if (v?.s.length && v.z.length) {
    // As v2: ~0.9 of the arrow spacing is the reference speed; both components use
    // the same pixels per unit, so directions are physical, not stretched by the axes.
    const spacing = W / (right - left) / v.s.length, k = 0.9 * spacing / v.ref;
    ctx.beginPath();
    for (let r = 0; r < v.z.length; r++) for (let c = 0; c < v.s.length; c++) {
      const a = v.u[r * v.s.length + c], w = v.w[r * v.s.length + c];
      if (a !== a || w !== w || Math.hypot(a, w) < 0.015 * v.ref) continue;
      arrow(ctx, px(v.s[c]), py(v.z[r]), a * k, -w * k);
    }
    // (light on a dark edge, as the map's: seen over any fill and the bare background)
    ctx.lineWidth = 2.6; ctx.strokeStyle = "#101c2bb0"; ctx.stroke();
    ctx.lineWidth = 1.25; ctx.strokeStyle = WIND_COLOR; ctx.stroke();
  }
  // (over the arrows)
  ctx.font = "11px system-ui"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.lineWidth = 3;
  for (const [x, y, text, color] of labels) {
    ctx.strokeStyle = color === "#000000" ? "#ffffff" : "#101c2b"; ctx.fillStyle = color;
    ctx.strokeText(text, x, y); ctx.fillText(text, x, y);
  }
  if(paths) {
    ctx.strokeStyle="#101c2b"; ctx.lineWidth=1;
    crossings(line,paths,(u,z,band)=>{
      if(z<z0 || z>z1) return;
      ctx.beginPath(); ctx.arc(px(u*d1),py(z),3,0,2*Math.PI);
      ctx.fillStyle=bands[band]; ctx.fill(); ctx.stroke();
    });
  }
  return v ? Math.round(0.9 * W / (right - left) / v.s.length) : 0;
}

/** The cursor follows distance continuously, even between sampled columns. */
export function sectionPoint([a,b,c,d]:Props["line"], fraction:number) {
  const u=Math.min(1,Math.max(0,fraction));
  return {x:a+u*(c-a),y:b+u*(d-b)};
}

function Locator({mapCanvas,view,line,point,data,revision}:Pick<Props,"mapCanvas"|"line"|"data"|"revision"> & {view:View;point?:Probe}) {
  const ref=useRef<HTMLCanvasElement>(null);
  const [a,b,c,d]=line;
  // Keep both endpoints in frame even when the map is zoomed into part of the transect.
  const left=Math.min(a,c,view.x0), right=Math.max(a,c,view.x1);
  const bottom=Math.min(b,d,view.y0), top=Math.max(b,d,view.y1);
  const scale=Math.min(144/(right-left),76/(top-bottom));
  const X=(x:number)=>80+(x-(left+right)/2)*scale;
  const Y=(y:number)=>46-(y-(top+bottom)/2)*scale;
  useLayoutEffect(()=>{
    const ctx=ref.current!.getContext("2d")!;
    ctx.clearRect(0,0,160,92);
    if(mapCanvas?.width && mapCanvas.height) ctx.drawImage(mapCanvas,X(view.x0),Y(view.y1),
      (view.x1-view.x0)*scale,(view.y1-view.y0)*scale);
  },[data,mapCanvas,view,revision,left,right,top,bottom]);
  return <div className="section-locator" role="img" aria-label="Map with section A to B and cursor position">
    <canvas width={160} height={92} ref={ref}/>
    <svg viewBox="0 0 160 92">
      <line x1={X(a)} y1={Y(b)} x2={X(c)} y2={Y(d)} stroke="white" strokeWidth="2"/>
      {[[a,b],[c,d]].map(([x,y],i)=><text key={i} x={X(x)} y={Y(y)+4} textAnchor="middle"
        fill="white" stroke="#101c2b" strokeWidth="3" paintOrder="stroke">{i?"B":"A"}</text>)}
      {point && <circle cx={X(point.x)} cy={Y(point.y)} r="4" stroke="#101c2b" fill="#fbbf24"/>}
    </svg>
  </div>;
}

function Slice({data,line,point,paths,locate,limits,stopPlayback,names,zoom,setZoom}:Cut & Pick<Props,"paths"|"locate"|"limits"|"stopPlayback"> & {names:string;point?:Probe;
  zoom?:PlotWindow; setZoom:(zoom?:PlotWindow)=>void}) {
  // The window moves here at once and is passed on (for every section, undo and the session) once still.
  const [moving,setMoving]=useState<PlotWindow>();
  const win=moving??zoom??WHOLE, [left,right,bottom,top]=win;
  const node=useRef<HTMLDivElement>(null), timer=useRef<number>(undefined);
  const [drag,setDrag]=useState<{start:number[];end:number[];from:PlotWindow;box:boolean}>();
  const at=(e:{clientX:number;clientY:number})=>{
    const r=node.current!.getBoundingClientRect();
    return [(e.clientX-r.left)/r.width,(r.bottom-e.clientY)/r.height];
  };
  const settle=(next:PlotWindow,wait=250)=>{
    setMoving(next);
    clearTimeout(timer.current);
    timer.current=window.setTimeout(()=>{setZoom(kept(next));setMoving(undefined);},wait);
  };
  const onWheel=useEffectEvent((e:WheelEvent)=>{
    if(!e.deltaY) return;
    e.preventDefault();
    if(!drag) settle(zoomAt(win,wheelFactor(e.deltaY,e.deltaMode,e.ctrlKey),...at(e)));
  });
  useEffect(()=>{
    const el=node.current!, handle=(e:WheelEvent)=>onWheel(e);
    el.addEventListener("wheel",handle,{passive:false}); // (React's is passive: the page would scroll)
    return ()=>{el.removeEventListener("wheel",handle);clearTimeout(timer.current);};
  },[!data.section]);
  const canvas = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<HTMLCanvasElement>(null);
  const fillCanvases = useRef<(HTMLCanvasElement | null)[]>([]);
  const [refPx, setRefPx] = useState(0);
  const { distance, heights, samples, section } = data;
  const w = distance?.length ?? 0, h = heights?.length ?? 0;
  const field = section; // the reply's own field and units, not the pending choice
  useLayoutEffect(() => {
    if (!field) return;
    const paint = (el: HTMLCanvasElement | null, values: Float32Array, palette: string[], lo: number, hi: number, log?: number) => {
      if (!el || !values) return;
      const ctx = el.getContext("2d")!;
      const image = ctx.createImageData(w, h);
      const pixels = new Uint32Array(image.data.buffer);
      const f = linear({ values, lo, hi, log }), c = colours(f.values, palette, f.lo!, f.hi!);
      for (let j = 0; j < h; j++) pixels.set(c.subarray(j * w, (j + 1) * w), (h - 1 - j) * w);
      ctx.putImageData(image, 0, 0);
    };
    paint(canvas.current, samples, field.palette, field.lo, field.hi, field.log);
    field.fills?.forEach((f, i) => f.lo !== null && f.hi !== null && paint(fillCanvases.current[i], f.values, f.palette, f.lo, f.hi, f.log));
  }, [data]);
  useLayoutEffect(() => {
    if (!field) return;
    const el = overlay.current!;
    const draw = () => setRefPx(drawOverlay(el, field, distance, heights,line,win,paths));
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(el);
    return () => observer.disconnect();
  }, [data,line,paths,win]);
  if(!field) return null;
  const u=point?(projection(line,point.x,point.y)-left)/(right-left):-1;
  const v=point?.z===undefined?undefined:(top-(point.z-heights[0])/(heights[h-1]-heights[0]))/(top-bottom);
  const height=(f:number)=>heights[0]+f*(heights[h-1]-heights[0]);
  const fill={left:-100*left/(right-left)+"%",top:-100*(1-top)/(top-bottom)+"%",
    width:100/(right-left)+"%",height:100/(top-bottom)+"%"};
  const zoomed=!!kept(win), box=drag?.box?[...drag.start,...drag.end]:undefined;
  return (
    <div className="slice" ref={node} tabIndex={0} role="group" aria-label={"Section "+names+". Plus and minus zoom, 0 resets."}
      style={{cursor:drag?.box?"crosshair":!zoomed?"crosshair":drag?"grabbing":"grab"}}
      onPointerLeave={() => locate(null)}
      onKeyDown={e=>{
        const f=e.target===e.currentTarget?zoomKey(e):undefined;
        if(f===undefined) return;
        e.preventDefault();
        settle(f?zoomAt(win,f):WHOLE,f?250:0);
      }}
      onDoubleClick={e=>{if(!(e.target as Element).closest(".legend")) settle(WHOLE,0);}}
      onPointerDown={e=>{
        if(e.button || !e.isPrimary) return;
        const start=at(e);
        e.currentTarget.setPointerCapture(e.pointerId);
        setDrag({start,end:start,from:win,box:e.shiftKey});
      }}
      onPointerMove={e=>{
        if(!drag) return;
        const end=at(e);
        setDrag({...drag,end});
        if(!drag.box && zoomed) settle(panBy(drag.from,end[0]-drag.start[0],end[1]-drag.start[1]));
      }}
      onPointerUp={()=>{
        if(drag?.box && Math.hypot(drag.end[0]-drag.start[0],drag.end[1]-drag.start[1])>.01)
          settle(boxOf(drag.from,drag.start,drag.end),0);
        setDrag(undefined);
      }}
      onLostPointerCapture={()=>setDrag(undefined)}
      onPointerMoveCapture={e => {
        const r = e.currentTarget.getBoundingClientRect();
        if(!r.width || !r.height || e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom)
          return locate(null);
        const u = left + (right - left) * Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
        const j = h - 1 - Math.min(h - 1, Math.max(0, Math.floor((1 - top + (top - bottom) * (e.clientY - r.top) / r.height) * h)));
        const i = Math.min(w - 1, Math.floor(u * w));
        const more = (field.fills ?? []).map(f => " · " + f.field + " " + value(f.values?.[j * w + i]) + " " + f.units + (f.mask ? " (" + where(f.mask) + ")" : "")).join("");
        locate({ ...sectionPoint(line,u),z:heights[j],
          text: (u*distance[w-1]).toFixed(2)+" km from "+names[0]+" · z " + heights[j].toFixed(2) + " km · " + field.field + (field.difference ? " difference " : " ") +
            value(samples[j * w + i], field.digits ?? 2) + " " + field.units + more });
      }}>
    <div className="altitude"><b>z (km)</b>{ticks(height(bottom),height(top)).map(z=>
      <span key={z} style={{bottom:100*(z-height(bottom))/(height(top)-height(bottom))+"%"}}>{z}</span>)}</div>
    <div className="distance"><span>{left?(distance[w-1]*left).toFixed(2):names[0]+" · 0"}</span><span>{(distance[w-1]*(left+right)/2).toFixed(2)} km</span>
      <span>{(distance[w-1]*right).toFixed(2)}{right===1 && " · "+names[1]}</span></div>
    <div className="slice-fills"><canvas ref={canvas} width={w} height={h} style={fill} />
    {field.fills?.map((f, i) => <canvas key={i} ref={el => { fillCanvases.current[i] = el; }} width={w} height={h}
      style={{ ...fill, opacity: f.opacity }} />)}</div>
    <canvas ref={overlay} className="section-overlay" />
    {field.vectors && refPx > 0 && <span className="section-ref">{refPx} px = {field.vectors.ref} {field.vectors.units} · {field.vectors.label}</span>}
    {u>=0 && u<=1 && <span style={{position:"absolute",pointerEvents:"none",left:u*100+"%",top:0,bottom:0,borderLeft:"1px dashed white"}}>
      {v!==undefined && v>=0 && v<=1 && <span className="section-dot" style={{top:v*100+"%"}}/>}
    </span>}
    {box && <span style={{position:"absolute",pointerEvents:"none",border:"1px solid var(--cyan)",left:100*Math.min(box[0],box[2])+"%",
      bottom:100*Math.min(box[1],box[3])+"%",width:100*Math.abs(box[2]-box[0])+"%",height:100*Math.abs(box[3]-box[1])+"%"}}/>}
    <Legend docked beside scale={field} units={field.units} edit={limits} start={stopPlayback} />
    </div>
  );
}

const where = (m: SectionMaskHead) =>
  `where ${m.field} ${({ ">=": "≥", "<=": "≤" } as Record<string, string>)[m.op] ?? m.op} ${m.value}${m.units ? " " + m.units : ""}`;

export function Section({ limits,stopPlayback,cuts,add,remove,paths,planes,togglePlanes,canEdit,placement, place, pin, unpin, maximized, mapCanvas, view, moves, revision, hover, unavailable, data, line, locate, fields, field: requested, choose, close, style = {}, selected, select, edit, tiled }: Props) {
  const {size,previous}=placement;
  const position=tiled?"tile":placement.position;
  const resize=(size:number)=>place({...placement,size});
  const setPosition=(next:string)=>place({...placement,position:next,previous:next==="maximize"?position:previous});
  const {section:field,distance,heights}=data;
  const w=distance?.length,h=heights?.length;
  const differenceNote = field?.difference ? " · " + field.difference : "";
  const maskNote = field?.mask ? " · " + where(field.mask) : "";
  return <>
    {(position==="dock" || position==="pin") &&
      <Divider label="Cross section" stacked={position==="dock"} size={size} change={resize} reset={()=>resize(35)}/>}
    <section className={"section " + position + (position==="float"?" floating":"")} style={{flexBasis:size+"%"}}
      data-selected={selected} onPointerDownCapture={select}>
    {!field ? <div className="bar" role="status">
      {unavailable ? "Section unavailable" : "Loading section…"}
      <button onClick={close}>{cuts.length?"Close all sections":"Close section"}</button>
    </div> : <>
    <div className="bar">
      {position==="float" && <Grip/>}
      {(maximized || position==="maximize" || position==="float") &&
        <Follow moves={moves}>{()=><Hovered store={hover}>{h=><Locator mapCanvas={mapCanvas} view={view()} revision={revision} data={data} line={line} point={h??undefined}/>}</Hovered>}</Follow>}
      <b title={field.label}>{field.field} ({field.units}){differenceNote}{maskNote} · {data.time_label}</b>
      {requested !== field.field && <span className="pending">loading {requested}…</span>}
      <FieldPicker fields={fields} title="Section field" value={requested} choose={choose} />
      A → B · {distance[w - 1].toFixed(2)} km · {heights[0].toFixed(1)}–{heights[h - 1].toFixed(1)} km
      {field?.terrain && " MSL"}{field?.note && " · "+field.note}
      <button disabled={!canEdit || cuts.length>=3} onClick={add} title="Draw another fixed line using the same field, layers and time">Add section</button>
      <button aria-pressed={planes} onClick={togglePlanes}>3D planes {planes?"on":"off"}</button>
      {placement.zoom && <button title="Show the whole section (0 or double-click)" onClick={()=>place({...placement,zoom:undefined})}>Reset zoom</button>}
      {paths && <small>Dots mark parcel trail crossings</small>}
      <button aria-pressed={selected} title="Show the section's settings in the inspector" onClick={edit}>Settings{
        (style.fills?.length || style.contours?.length || style.vectors || style.minus) ? " · " +
          ((style.fills?.length ?? 0) + (style.contours?.length ?? 0) + (style.vectors ? 1 : 0) + (style.minus ? 1 : 0)) : ""}</button>
      <select aria-label="Section position" value={position} onChange={e => {
        locate(null);
        if(e.target.value==="tile") return pin?.();
        if(tiled) unpin();
        setPosition(e.target.value);
      }}>
        {(tiled || pin) && <option value="tile">Own panel</option>}
        <option value="dock">Dock below map</option><option value="pin">Dock beside map</option><option value="float">Float</option>
        {!tiled && <option value="maximize">Maximize</option>}
      </select>
      {position==="maximize" && <button onClick={()=>{locate(null);setPosition(previous);}}>Restore</button>}
      <button onClick={close}>{cuts.length?"Close all sections":"Close section"}</button>
    </div>
    <div style={{display:"flex",flex:1,minHeight:0,overflowX:cuts.length?"auto":"visible"}}>
      {[{line,data},...cuts].map((cut,i)=><div key={i} style={{display:"flex",flexDirection:"column",flex:1,minWidth:cuts.length?270:0}}>
        {!!cuts.length && <div className="bar"><b>{ends(i)[0]} → {ends(i)[1]}</b>
          <button disabled={!canEdit} onClick={()=>remove(i)}>Remove {ends(i)}</button></div>}
        <Hovered store={hover}>{h=><Slice {...cut} names={ends(i)} paths={paths} locate={locate} limits={limits} stopPlayback={stopPlayback} point={h??undefined}
          zoom={placement.zoom} setZoom={zoom=>place({...placement,zoom})}/>}</Hovered>
      </div>)}
    </div>
    </>}
  </section></>;
}

/** The section's inspector tabs. */
export const sectionParts = (style: SectionStyle = {}): Part[] => [
  { key: "fill", label: "Fill", note: style.fills?.length && style.fills.length + 1 },
  { key: "contours", label: "Contours", note: style.contours?.length },
  { key: "vectors", label: "Vectors", note: style.vectors && "on" },
];

/** The section's own layers in the inspector (v2 xsec.py): applied together, as they cost one
 * read. The hidden tabs stay mounted, so one Apply sends the whole draft. */
export function SectionSettings({ part, show, style = {}, fields, field, choose, frames, labels, comparison, t, apply, also, drafting }: {
  part: string; show: (part: string) => void; field: string; choose: (name: string) => void;
  style?: SectionStyle; fields: Field[]; frames: string[]; labels: string[];
  comparison?: { source: string; name: string }; t: number; apply: (style: SectionStyle) => void;
  also?: (layer: Copied) => ReactNode; drafting?: (on: boolean) => void; // (a layer's "Also show on…"; whether edits wait for Apply)
}) {
  const [draft, setDraft] = useState<SectionStyle>(style);
  const set = (change: Partial<SectionStyle>) => setDraft(d => ({ ...d, ...change }));
  const num = (v: string) => v.trim() === "" ? undefined : Number(v);
  const fills = draft.fills ?? [], contours = draft.contours ?? [];
  const vectorFields = new Set(fields.map(f => f.name));
  const vectorOptions = [...frames.length ? [["wind", "Wind"]] : [],
    ...vectorFields.has("xvort") && vectorFields.has("yvort") ? [["hvort", "Horizontal vorticity"]] : []];
  const rangeOk = (draft.low === undefined) === (draft.high === undefined) &&
    (draft.low === undefined || draft.low < draft.high!);
  const spanOk = draft.bottom === undefined || draft.top === undefined || draft.bottom < draft.top;
  const minusKey = !draft.minus ? "" : draft.minus.source ? "comparison" : "output";
  const changed = JSON.stringify(draft) !== JSON.stringify(style);
  useEffect(() => { drafting?.(changed); return () => drafting?.(false); }, [changed, drafting]);
  const mapContour = ({ field, levels, color }: typeof contours[number]) => ({ field, levels, style: { ...CONTOUR_STYLE, color } });
  // An invalid value on a hidden tab opens that tab; the browser cannot point at it otherwise.
  const tab = (key: string) => ({ className: "part", hidden: part !== key, onInvalid: () => show(key) });
  return <div className="section-view"><form className="section-layers" onSubmit={e => {
    e.preventDefault();
    const clean = Object.fromEntries(Object.entries(draft).filter(([, v]) =>
      v !== undefined && !(Array.isArray(v) && !v.length))) as SectionStyle;
    apply(clean);
  }}>
    <div {...tab("fill")}>
    <FieldPicker fields={fields} title="Section field" value={field} choose={choose} />
    <fieldset><legend>Heights (km) and range</legend>
      <label>Bottom<input type="number" step="any" defaultValue={draft.bottom} onChange={e => set({ bottom: num(e.target.value) })} /></label>
      <label>Top<input type="number" step="any" min={0} defaultValue={draft.top} onChange={e => set({ top: num(e.target.value) })} /></label>
      <label>Min<input type="number" step="any" defaultValue={draft.low} onChange={e => set({ low: num(e.target.value) })} /></label>
      <label>Max<input type="number" step="any" defaultValue={draft.high} onChange={e => set({ high: num(e.target.value) })} /></label>
      <label>Palette<select value={draft.cmap ?? ""} onChange={e => set({ cmap: e.target.value || undefined })}>
        <option value="">Field default</option>{palettes.map(p => <option key={p}>{p}</option>)}</select></label>
      <label title="With negative values: symmetric, linear near 0"><input type="checkbox" checked={!!draft.log} onChange={e => set({ log: e.target.checked || undefined })} />Log colours</label>
    </fieldset>
    <fieldset><legend>Difference</legend>
      <select aria-label="Section difference" value={minusKey} onChange={e => set({ minus:
        e.target.value === "output" ? { t: Math.max(0, t - 1) } :
        e.target.value === "comparison" && comparison ? { source: comparison.source } : undefined })}>
        <option value="">None</option>
        <option value="output">Minus another output of this run</option>
        {comparison && <option value="comparison">Minus {comparison.name} (matched time)</option>}
      </select>
      {minusKey === "output" && <select aria-label="Output to subtract" value={draft.minus!.t}
        onChange={e => set({ minus: { t: Number(e.target.value) } })}>
        {labels.map((label, i) => <option key={i} value={i}>{label}</option>)}</select>}
      {minusKey && <small>Same field, units and transect. The other layers stay undifferenced.</small>}
    </fieldset>
    <MaskEditor label="Section mask" fields={fields.filter(f => f.ndim === 3)} mask={draft.mask && { ...draft.mask, k: 0 }}
      change={m => set({ mask: m && { field: m.field, op: m.op, value: m.value } })} />
    <fieldset><legend>Fills drawn over ({fills.length}/{MAX_LAYERS})</legend>
      {fills.map((f, i) => <div key={i}><div className="row">
        <FieldPicker fields={fields} title={"Section fill " + (i + 2)} value={f.field}
          choose={field => set({ fills: fills.map((o, j) => j === i ? { ...o, field } : o) })} />
        <label>Opacity<input type="number" min={0} max={1} step={0.05} value={f.opacity}
          onChange={e => set({ fills: fills.map((o, j) => j === i ? { ...o, opacity: Math.min(1, Math.max(0, Number(e.target.value))) } : o) })} /></label>
        <label title="Logarithmic colours"><input type="checkbox" checked={!!f.log}
          onChange={e => set({ fills: fills.map((o, j) => j === i ? { ...o, log: e.target.checked || undefined } : o) })} />Log</label>
        <button type="button" aria-label={"Remove section fill " + (i + 2)} onClick={() => set({ fills: fills.filter((_, j) => j !== i) })}>×</button></div>
        <MaskEditor label={"Section fill " + (i + 2) + " mask"} fields={fields.filter(f => f.ndim === 3)} mask={f.mask && { ...f.mask, k: 0 }}
          change={m => set({ fills: fills.map((o, j) => j === i ? { ...o, mask: m && { field: m.field, op: m.op, value: m.value } } : o) })} />
      </div>)}
      {fills.length < MAX_LAYERS && <FieldPicker fields={fields} title="Add section fill" value=""
        choose={field => set({ fills: [...fills, { field, opacity: 0.6 }] })} />}
    </fieldset>
    </div>
    <div {...tab("contours")}>
    <fieldset><legend>Contours ({contours.length}/{MAX_LAYERS})</legend>
      {contours.map((c, i) => <div key={i}><div className="row">
        <FieldPicker fields={fields} title={"Section contour " + (i + 1)} value={c.field}
          choose={field => set({ contours: contours.map((o, j) => j === i ? { ...o, field } : o) })} />
        <label>Levels<input defaultValue={c.levels} aria-label={"Section contour " + (i + 1) + " levels"} style={{ width: 90 }}
          onChange={e => set({ contours: contours.map((o, j) => j === i ? { ...o, levels: e.target.value || "auto" } : o) })} /></label>
        <input type="color" aria-label={"Section contour " + (i + 1) + " colour"} value={c.color}
          onChange={e => set({ contours: contours.map((o, j) => j === i ? { ...o, color: e.target.value } : o) })} />
        <button type="button" aria-label={"Remove section contour " + (i + 1)} onClick={() => set({ contours: contours.filter((_, j) => j !== i) })}>×</button></div>
        {also?.({ contour: mapContour(c), others: contours.filter((_, j) => j !== i).map(mapContour) })}
      </div>)}
      {contours.length < MAX_LAYERS && <FieldPicker fields={fields} title="Add section contour" value=""
        choose={field => set({ contours: [...contours, { field, levels: "auto", color: COLORS[contours.length] }] })} />}
      <small>Levels: auto, a list (5, 15, 25) or start:stop:step. Negative levels dash.</small>
    </fieldset>
    </div>
    <div {...tab("vectors")}>
    <fieldset><legend>In-plane vectors</legend>
      <select aria-label="Section vectors" value={draft.vectors?.vector ?? ""} onChange={e => set({ vectors:
        e.target.value ? { frame: frames[0] ?? "ground", across: 28, ...draft.vectors, vector: e.target.value } : undefined })}>
        <option value="">Off</option>
        {vectorOptions.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
      {draft.vectors?.vector === "wind" && <select aria-label="Section wind frame" value={draft.vectors.frame}
        onChange={e => set({ vectors: { ...draft.vectors!, frame: e.target.value } })}>
        {frames.map(f => <option key={f} value={f}>{f}-relative</option>)}</select>}
      {draft.vectors && <>
        <label>Across<input type="number" min={4} max={80} value={draft.vectors.across}
          onChange={e => set({ vectors: { ...draft.vectors!, across: Math.min(80, Math.max(4, Math.trunc(Number(e.target.value)))) } })} /></label>
        <label>Reference arrow{draft.vectors.vector==="wind"?" (m/s)":""}<input type="number" min={0} step="any" placeholder="default" defaultValue={draft.vectors.ref}
          onChange={e => set({ vectors: { ...draft.vectors!, ref: num(e.target.value) || undefined } })} /></label>
        <small>Along-section and vertical components, at the same scale on screen.</small>
        {also?.({ wind: { style: "arrows", ref: draft.vectors.ref, ...draft.vectors.vector === "wind" ? { frame: draft.vectors.frame } :
          { vector: draft.vectors.vector, frame: frames[0] } }, others: [] })}
      </>}
    </fieldset>
    </div>
    {!spanOk && <small role="alert">Bottom must be below top.</small>}
    {!rangeOk && <small role="alert">Give both Min and Max, Min below Max, or neither (automatic).</small>}
    <button disabled={!changed || !rangeOk || !spanOk}>Apply to section</button>
    <button type="button" disabled={!Object.keys(style).length} onClick={() => apply({})}>Reset section</button>
  </form></div>;
}
