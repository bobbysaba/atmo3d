import type { PackageToolInfo } from "../explore/PackageTool";
import { maskParam, type FillMask } from "./masks";
import type { Level } from "./level";
import type { ParcelDisplay } from "./parcelData";
// The Python service's replies (packages/core/src/atmo3d/api).

// aliases: the reader's role words for search (optional; older services send none)
export type Field = { derived?: boolean; group: string; name: string; label: string; units: string; ndim: number; aliases?: string[];
  tracked?: boolean; // (needs a tracked storm's motion: offered once there is one)
  user?: { expr: string; label: string; editable: boolean } };
/** One of your saved fields this run cannot make, and why. */
export type UserOff = { name: string; label: string; units: string; expr: string; why: string };

type Source = { version: number; source: string };

const SOURCE = "atmo3d.source"; // (this tab's, which a browser reload keeps)
/** This tab's own name for the run it has open ("": none yet). */
export const tabSource = () => { try { return sessionStorage.getItem(SOURCE) ?? ""; } catch { return ""; } };
export const keepSource = (source: string) => { try { sessionStorage.setItem(SOURCE, source); } catch { /* the newest run opens after a reload */ } };

/** A public demo (atmo3d --public): view only. The service refuses the rest
 * with this note; the controls for it say so too. */
export const DEMO_WHY = "Not in the public demo. Install atmo3d to use this on your own data.";
let demoOn = false;
export const isDemo = () => demoOn;
/** Each run a page opens: a demo's page reports the visitor's activity, at most every 30 s
 * (the service closes pages left idle, to make room for other visitors). */
export function startDemo(run: { public?: boolean }) {
  if (!run.public || demoOn) return;
  demoOn = true;
  let last = 0;
  const active = () => {
    if (Date.now() - last < 30000) return;
    last = Date.now();
    void fetch("api/ping?source_id=" + tabSource(), { cache: "no-store" }).catch(() => {});
  };
  for (const name of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"])
    addEventListener(name, active, { passive: true });
}

export function checkSource(info: Source) {
  if (info.version !== 1 || !info.source)
    throw new Error("Incompatible service. Reload the page from the matching atmo3d installation.");
}

export type RunInfo = Source & {
  pressure_error?: string;
  public?: boolean; // (a public demo: isDemo)
  track_metrics?: Record<string,string> | null;
  native_parcels?: boolean;
  maxpix?: number;
  user_off?: UserOff[];
  tools: PackageToolInfo[]; // (the data type's own)
  uniform_grid?: boolean;
  /** A 3D grid, stretched or not, or a radar's sweeps: volumes can be drawn (surface arrows where it has winds). */
  scene_layers?: boolean;
  streamlines?: boolean;
  storm_winds?: boolean;
  wind_frames?: string[];
  vectors?: {key:string;label:string;units:string}[];
  base_state?: boolean;
  start?: number; // (the output to open at: the first with echo)
  interpolated?: boolean; // (a comparison on another grid)
  terrain?: boolean; // (levels follow the ground: heights above sea level differ from above ground)
  name: string; path: string; model: string;
  view_note?: string; // ("regridded: linear, 0.5 km × 0.5 km", said on the maps)
  xh?:number[]; yh?:number[]; ni?: number; nj?: number; extent: [number, number, number, number]; nk: number;
  times: number[]; time_labels: string[];
  z?: number[];
  // Absent means unsupported. False means the run lacks required inputs.
  capabilities: Partial<Record<string, boolean>>;
  fields: Field[]; refl?: string; fill: string; contour: string; timing: boolean;
};

/** Whether sections and 3D can be drawn: a grid's levels, or data sampled at any height (radar sweeps, which have no z). */
export const hasVolumes = (run: Pick<RunInfo,"z"|"scene_layers">) => !!run.z || !!run.scene_layers;

export type Analysis = {expr:string;units:string;reduce?:{op:"max"|"min"|"mean"|"sum";t0:number;t1:number;every:number}};
export type Layer = {
  analysis?:Analysis; used?:number;
  log?: number; // (a log colour scale: 0 plain, else a symmetric one's linthresh)
  cmap?: string; opacity?: number; zero?: boolean; // (zero: the palette keeps its middle on 0, so it depends on lo and hi)
  kind: "fill" | "contour"; field: string; label: string; units: string;
  k: Level; z: number | null; lo: number | null; hi: number | null;
  array?: string; // (a further contour's arrays: contour1, contour2…)
  level_text?: string; digits?: number; palette?: string[]; levels?: number[];
  decisions?: {status:string;value?:number;time?:string}[];
  counts?: Float32Array;
  values: Float32Array; // (ny, nx), row-major from the south
  pos?: Float32Array; neg?: Float32Array; // contour lines: x row then y row, NaN between
  marks?: {pos:[number,number][]; neg:[number,number][]}; // each level's first point index in pos/neg
};

export type MapData = {
  labelTime?:number; // open-run output for annotations on the comparison reference pane
  panel_folder?:string; panel_target?:number; panel_events?:[number,number]|null; panel_t?:number; panel_source?:string;
  alignment?:string;
  pair?:{a:Layer;b:Layer;t:number;time:number;time_label:string};
  floorShape?: [number,number]; floorStride?: number; floorXYZ?: Float32Array; floorRGBA?: Float32Array;
  shells?: {color:string;opacity:number;xyz:Float32Array;faces:Float32Array}[];
  arrows?: Float32Array;
  flow?:Float32Array; seeds?:Float32Array; stream_count?:number;
  u?: Float32Array; v?: Float32Array;
  winds?: ({u: Float32Array; v: Float32Array} | undefined)[]; // (further vectors, as MapQuery.winds; a gap where storm motion is unknown)
  section?: SectionHead;
  distance: Float32Array; heights: Float32Array; samples: Float32Array;
  xyz?: Float32Array; faces?: Float32Array; step?: number | null; stride?: number;
  note?: string; // (3D of data with no grid: how it was sampled)
  t: number; time: number; time_label: string;
  window: { i0: number; i1: number; j0: number; j1: number; stride: number };
  server: { job: number; read: number; disk_reads: number; cached: boolean };
  xc: Float32Array; yc: Float32Array; xf: Float32Array; yf: Float32Array;
  layers: Layer[];
};

export type SectionLayerHead = { field: string; label: string; units: string };
export type SectionMaskHead = { field: string; label: string; units: string; op: string; value: number };
export type SectionHead = SectionLayerHead & {
  log?: number; lo: number; hi: number; palette: string[]; terrain: boolean; digits?: number;
  bottom?: number; top?: number; cmap?: string; difference?: string; note?: string;
  mask?: SectionMaskHead;
  fills?: (SectionLayerHead & { log?: number; lo: number | null; hi: number | null; opacity: number; palette: string[]; values: Float32Array; mask?: SectionMaskHead })[];
  contours?: (SectionLayerHead & { color: string; levels: number[]; pos: Float32Array; neg: Float32Array;
    marks: {pos:[number,number][]; neg:[number,number][]} })[];
  vectors?: { label: string; units: string; ref: number; s: Float32Array; z: Float32Array; u: Float32Array; w: Float32Array };
};
/** v2 viewer/xsec.py's further section layers (api/sections.py SectionStyle). */
export type SectionStyle = {
  bottom?: number; top?: number; low?: number; high?: number; cmap?: string; log?: boolean;
  fills?: { field: string; opacity: number; cmap?: string; log?: boolean; mask?: SectionMask }[]; // (each its own mask)
  contours?: { field: string; levels: string; color: string }[];
  vectors?: { vector: string; frame: string; across: number; ref?: number };
  minus?: { source?: string; t?: number }; // this run's output t, or the comparison run's
  mask?: SectionMask;
};
// Another 3D field on the transect passing a threshold (api/sections.py SectionMask).
export type SectionMask = { field: string; op: ">" | ">=" | "<" | "<="; value: number };

export type Bounds = [number, number];
export const palettes = ["viridis","plasma","inferno","magma","cividis","turbo","RdBu_r","BrBG","reflectivity"];
// vector: a RunInfo.vectors key (absent: the wind); density: symbols per unit length against the normal spacing
export type Wind = { ref?: number; frame: string; k: Level; style: "arrows" | "barbs" | "streamlines"; vector?: string; color?: string; density?: number };
export const MAX_WINDS = 4;
/** A map's vector layers in order: the first (wind), then the rest. */
export const windList = (q: Pick<MapQuery, "wind" | "winds">): Wind[] => q.wind ? [q.wind, ...q.winds ?? []] : [];
export const withWinds = <Q extends MapQuery>(q: Q, [wind, ...rest]: Wind[]): Q => ({ ...q, wind, winds: rest.length ? rest : undefined });
// mask: drawn only where another 3D or 2D field passes a threshold (k unused: the whole column)
export type Surface = { field: string; iso: number; color: string; opacity: number; mask?: FillMask };
// A map contour's look; drawn on the client (no request). Names as in the Figures contour layer.
export type ContourStyle = { color: string; lw: number; neg_dashed: boolean; clabel: boolean };
export const CONTOUR_STYLE: ContourStyle = { color: "#f2f7ff", lw: 1.5, neg_dashed: true, clabel: true };
// A further map contour, after the first (contour, ck, levels, contourStyle).
export type Contour = { field: string; k: Level; levels: string; style?: ContourStyle };
export const MAX_CONTOURS = 5;
// dt: output offset from the shared time; hold: frozen at that output (presentation stays editable).
// view: a linked map's own window (km), independent of map 1's extent; cursor false: it shows
// only its own crosshair (links.ts kinds "extent" and "cursor", with map 1 as the leader)
// Event anchors are model seconds so a rescan cannot silently move an event to another output.
type PanelMatching = {panelEvents?:[number,number]; panelTolerance?:number};
export type Panel = PanelMatching & { folder?:string; layers?: Pick<MapQuery,"contour"|"ck"|"levels"|"contourStyle"|"contours"|"analysis"|"overlays"|"wind"|"winds"|"bands">; storm?:number; offset?:[number,number]; cmap?: string; log?: boolean; field: string; k: Level; bounds?: Bounds; dt?: number; hold?: number;
  view?: [number, number, number, number]; timeGroup?: "B"; extentGroup?: "B"; selectionGroup?: "B";
  cursor?: false | "B"; scaleGroup?: "A" | "B" };

/** The output a linked panel shows at shared time t, or undefined in a gap. */
export function panelTime(p: Pick<Panel,"dt"|"hold">, t: number, n: number) {
  const at = p.hold ?? t + (p.dt ?? 0);
  return Number.isInteger(at) && at >= 0 && at < n ? at : undefined;
}
// mask: this overlay's own threshold on another field (masks.ts); cells failing it are missing
export type Overlay = Panel & { opacity: number; hidden: boolean; mask?: FillMask };
export type ParcelRule = {shape?:"disc"|"sphere"|"box";half_y?:number;center_z?:number;
  sampling?:"stride"|"random";seed?:number;first?:boolean;x:number;y:number;radius:number;bottom:number;top:number;cap:number;
  where:{var:string;min:number|null;max:number|null}[]};
export type ParcelSet = {rule?:ParcelRule;name:string; ids:number[]; time:number; matched:number; display?:ParcelDisplay};
export type Selections = {sets:ParcelSet[]; active:number};
export type Stream = {frame:string; n:number; z:number; box?:[number,number,number,number]};
export type Ensemble = {
  labels?:string[][]; events?:number[];
  alignment?:string; trackSummary?:string[]; minimumPercent?:number;
  subset?: {title:string;rule:string};
  spatial?: "cell"|"circle"|"region"; radius?:number; minutes?:number; box?:RunInfo["extent"];
  id:string; folders:string[]; stat:string; minimum:number; threshold:number; above:boolean; percentile:number;
};
export type MapQuery = PanelMatching & {
  panelFolder?:string;
  ensemble?: Ensemble;
  comparison?: {alignment?:string;triptych?:boolean;shared?:Bounds;colors?:string;events?:number[]; run: RunInfo; t?: number; percent: boolean};
  motion?:[number,number];
  volume?:{field:string;opacity:number;cmap?:string;range?:Bounds};
  ztop?:number; exag?:number; floorZ?:number; // (3D: its top, km, 15 unless set; vertical exaggeration, drawn on the client; the floor field's height)
  arrows?:string; arrowRef?:number;
  stream?:Stream;
  parcels?: Selections;
  cmap?: string; log?: boolean; overlays?: Overlay[]; wind?: Wind; winds?: Wind[]; floor?: string; surfaces?: Surface[];
  mask?: FillMask; // (one overlay's request: its fill's mask)
  bounds?: Bounds;
  analysis?:Analysis;
  primaryStorm?:number;
  second?: Panel;
  extra?: Panel[];
  relative?: {panel:number; origin:[number,number]};
  line?: [number, number, number, number];
  cuts?: [number, number, number, number][];
  section?: string; // the transect's 3D field, independent of the map layers
  sectionStyle?: SectionStyle;
  iso?: number; sigma?: number; res?: number; // (res: the 3D surfaces' grid stride; absent: automatic)
  mode?: "map" | "linked" | "scene"; scene?: boolean; sceneBox?: RunInfo["extent"];
  t: number; fill: string; fk: Level; contour: string; ck: Level;
  levels: string; contourStyle?: ContourStyle; contours?: Contour[]; view?: [number, number, number, number]; maxpix: number;
  bands?: number; // (the fill as this many filled-contour bands, 5–40; absent: native cells. Drawn on the client)
};

/** One /api/map reply: uint32 header length, JSON header, then word-aligned float32 or scaled int16 arrays. */
export function unpack(buf: ArrayBuffer) {
  const n = new DataView(buf).getUint32(0, true);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  checkSource(head);
  const data = 4 + n;
  const arr: Record<string, Float32Array> = {};
  const arrays = head.arrays as { name: string; offset: number; digits?: number; shuffled?: boolean; delta?: boolean; shape: number[] }[];
  const shuffled = arrays.some(a=>a.shuffled);
  for (const a of arrays) {
    const size = a.shape.reduce((p, q) => p * q, 1);
    let start = data + 4 * a.offset, buffer = buf;
    if (a.shuffled) {
      const width = a.digits === undefined ? 4 : 2;
      const bytes = new Uint8Array(buf, start, size * width);
      buffer = new ArrayBuffer(bytes.length);
      // Reassemble the byte planes and undo modular differences in one pass.
      // Integer arithmetic preserves the bit patterns of NaNs and signed zero.
      let word=0;
      if (width===2) {
        const out=new Uint16Array(buffer);
        for(let i=0;i<size;i++) {
          const code=bytes[i] | bytes[size+i]<<8;
          out[i]=word=a.delta ? (word+code)&65535 : code;
        }
      } else {
        const out=new Uint32Array(buffer);
        for(let i=0;i<size;i++) {
          const code=bytes[i] | bytes[size+i]<<8 | bytes[2*size+i]<<16 | bytes[3*size+i]<<24;
          out[i]=word=a.delta ? (word+code)|0 : code;
        }
      }
      start = 0;
    }
    if (a.digits === undefined) {
      const values = new Float32Array(buffer, start, size);
      // Small coordinate views must not retain the entire shuffled response.
      arr[a.name] = shuffled && !a.shuffled ? values.slice() : values;
    } else {
      const codes = new Int16Array(buffer, start, size), scale = 10 ** a.digits;
      const values = arr[a.name] = new Float32Array(size);
      for (let i = 0; i < size; i++) values[i] = codes[i] === -32768 ? NaN : codes[i] / scale;
    }
  }
  return {head,arr};
}

export function parseMap(buf: ArrayBuffer, source: string, session: string, rev: number, t: number, folder?:string): MapData {
  const {head,arr} = unpack(buf);
  if (head.source !== source || head.session !== session || head.rev !== rev || head.t !== t || head.panel_folder !== folder)
    throw new Error("Map reply does not match the requested run or frame. Reload the page.");
  const layers = (head.layers as Omit<Layer, "values">[]).map((l) => ({
    ...l,
    counts: arr[`${l.array ?? l.kind}:counts`],
    values: arr[`${l.array ?? l.kind}:values`],
    pos: arr[`${l.array ?? l.kind}:pos`],
    neg: arr[`${l.array ?? l.kind}:neg`],
  }));
  if(head.pair) {
    const {t,time,time_label,...scale}=head.pair;
    const {field,k,z}=layers[0];
    const raw={kind:"fill" as const,field,k,z,...scale};
    head.pair={t,time,time_label,a:{...raw,values:arr["pair:a"]},b:{...raw,values:arr["pair:b"]}};
  }
  const winds=[1,2,3].map(i=>arr[`wind${i}:u`] && {u:arr[`wind${i}:u`],v:arr[`wind${i}:v`]});
  const shells=head.shells?.map((s:{color:string;opacity:number},i:number)=>({
    ...s,xyz:arr["shell"+i],faces:arr["indices"+i],
  }));
  if(head.section) {
    const s=head.section;
    s.fills=s.fills?.map((f:object,i:number)=>({...f,values:arr[`section:fill${i}`]}));
    s.contours=s.contours?.map((c:object,i:number)=>({...c,pos:arr[`section:contour${i}:pos`],neg:arr[`section:contour${i}:neg`]}));
    if(s.vectors) s.vectors={...s.vectors,s:arr["vec:s"],z:arr["vec:z"],u:arr["vec:u"],w:arr["vec:w"]};
  }
  return { ...head, shells, floorXYZ:arr.floorXYZ, floorRGBA:arr.floorRGBA, arrows:arr.arrows, flow:arr.flow, seeds:arr.seeds, u: arr.u, v: arr.v, winds, layers, distance: arr.distance, heights: arr.heights, samples: arr.section, xyz: arr.xyz, faces: arr.faces, xc: arr.xc, yc: arr.yc, xf: arr.xf, yf: arr.yf };
}

export function trackedWind(q:MapQuery) {
  return windList(q).some(w=>w.frame==="storm") || ((q.scene || q.mode==="scene") && (q.arrows==="storm" || q.stream?.frame==="storm"));
}

let trackedFields=new Set<string>();
/** The open run's fields that need a tracked storm's motion. */
export function knownTracked(fields:Field[]) { trackedFields=new Set(fields.filter(f=>f.tracked).map(f=>f.name)); }

/** Whether a view's layers (its linked maps aside, which have their own storms) take the tracked motion. */
export function usesMotion(q:MapQuery) {
  if(trackedWind(q)) return true;
  if(!trackedFields.size) return false;
  const {fills=[],contours=[],mask}=q.sectionStyle??{};
  const layers=[...q.contours??[],...q.overlays??[],...q.surfaces??[],...fills,...contours,q.volume,{mask:q.mask},{mask}] as
    ({field?:string;mask?:{field:string}}|undefined)[];
  return [q.fill,q.contour,q.section,q.floor,...layers.flatMap(l=>[l?.field,l?.mask?.field])].some(n=>n!==undefined && trackedFields.has(n));
}

export function mapUrl(q: MapQuery, sectionOnly = false): string {
  const p = new URLSearchParams({
    mode: q.mode ?? "map", t: String(q.t), fill: q.fill, fk: String(q.fk), contour: q.contour,
    ck: String(q.ck), levels: q.levels, maxpix: String(q.maxpix),
  });
  if(q.panelFolder) {
    p.set("panel_folder",q.panelFolder);
    q.panelEvents?.forEach(t=>p.append("panel_events",String(t)));
    if(q.panelTolerance!==undefined) p.set("panel_tolerance",String(q.panelTolerance));
  }
  if (sectionOnly) {
    p.set("mode", "section");
    p.set("contour", "");
    p.set("section", q.section || q.contour);
    if (q.line) p.set("line", q.line.join(","));
    if (q.sectionStyle) p.set("section_style", JSON.stringify(q.sectionStyle));
    if (usesMotion(q) && q.motion) {
      p.set("storm_u",String(q.motion[0]));
      p.set("storm_v",String(q.motion[1]));
    }
    return `api/map?${p}`;
  }
  if (q.mode === "scene") {
    if (q.sceneBox) p.set("scene_box",q.sceneBox.join(","));
    if (q.volume) {
      p.set("fog",q.volume.field);
      p.set("opacity",String(q.volume.opacity));
      if (q.volume.cmap) p.set("fog_cmap",q.volume.cmap);
      if (q.volume.range) {p.set("fog_low",String(q.volume.range[0]));p.set("fog_high",String(q.volume.range[1]));}
    }
    if (q.arrows && (q.arrows!=="storm" || q.motion)) {
      p.set("arrows",q.arrows);
      if(q.arrowRef!==undefined) p.set("arrow_ref",String(q.arrowRef));
    }
    if (q.stream && (q.stream.frame!=="storm" || q.motion)) p.set("stream",JSON.stringify({...q.stream,top:q.ztop}));
    if (q.ztop) p.set("ztop",String(q.ztop));
    if (q.floor) p.set("floor",q.floor);
    if (q.floor && q.floorZ) p.set("floor_z",String(q.floorZ));
    if (q.surfaces?.length) p.set("iso_field", q.surfaces[0].field);
    p.set("iso", String(q.surfaces?.[0].iso ?? q.iso ?? 10));
    p.set("sigma", String(q.sigma ?? 0.5));
    if (q.res) p.set("res", String(q.res));
  }
  for(const i of q.ensemble?.events??q.comparison?.events??[]) p.append("events",String(i));
  if (q.ensemble) {
    const {id,stat,minimum,threshold,above,percentile} = q.ensemble;
    p.set("ensemble_id",id);
    if(q.ensemble.alignment) p.set("alignment_id",q.ensemble.alignment);
    if(q.ensemble.minimumPercent!==undefined && stat!=="count")
      p.set("minimum_percent",String(q.ensemble.minimumPercent));
    if(q.ensemble.subset) p.set("subset",q.ensemble.subset.rule);
    if (stat==="prob") {
      const {spatial,radius,minutes,box}=q.ensemble;
      if (minutes) p.set("past_minutes",String(minutes));
      if (spatial==="circle") p.set("radius_km",String(radius??1));
      if (spatial==="region" && box) p.set("region_box",box.join(","));
    }
    for (const [key,value] of Object.entries({stat,minimum,threshold,above,percentile})) p.set(key,String(value));
  }
  if (q.comparison) {
    p.set("reference_id", q.comparison.run.source);
    if(q.comparison.alignment) p.set("alignment_id",q.comparison.alignment);
    if (q.comparison.t !== undefined) p.set("reference_t", String(q.comparison.t));
    if (q.comparison.percent) p.set("percent", "true");
    if(q.comparison.triptych) {
      p.set("triptych","true");
      if(q.comparison.colors) p.set("shared_cmap",q.comparison.colors);
      if(q.comparison.shared) {
        p.set("shared_low",String(q.comparison.shared[0]));
        p.set("shared_high",String(q.comparison.shared[1]));
      }
    }
  }
  if (q.contour && q.contours?.length) p.set("contours", JSON.stringify(q.contours.map(({ field, k, levels }) => ({ field, k, levels }))));
  if (q.cmap) p.set("cmap", q.cmap);
  if (q.log) p.set("log", "true");
  if (q.mask) p.set("mask", maskParam(q.mask));
  if (usesMotion(q) && q.motion) {
    p.set("storm_u",String(q.motion[0]));
    p.set("storm_v",String(q.motion[1]));
  }
  if (q.wind && (q.wind.frame!=="storm" || q.motion)) {
    p.set("wind", q.wind.frame);
    p.set("wk", String(q.wind.k));
    if (q.wind.vector) p.set("vector", q.wind.vector);
  }
  if (q.wind && q.winds?.length) p.set("winds", JSON.stringify(q.winds.map(({frame,k,vector}) =>
    frame!=="storm" || q.motion ? {frame,k,vector} : null)));
  if (q.bounds) {
    p.set("low", String(q.bounds[0]));
    p.set("high", String(q.bounds[1]));
  }
  if (q.line) p.set("line", q.line.join(","));
  if (q.line && q.section) p.set("section", q.section);
  if (q.line && q.sectionStyle && Object.keys(q.sectionStyle).length) p.set("section_style", JSON.stringify(q.sectionStyle));
  if (q.view) p.set("view", q.view.map((v) => v.toFixed(3)).join(","));
  return `api/map?${p}`;
}

export function panelTiming(data:Pick<MapData,"panel_target"|"time"|"panel_events">) {
  if(data.panel_target===undefined) return "";
  const seconds=(n:number)=>Number(n.toPrecision(7));
  const offset=seconds(data.time-data.panel_target);
  const mode=data.panel_events?"Event "+seconds(data.time-data.panel_events[1])+" s":"Model time";
  return mode+(offset===0?" · exact":" · "+(offset>0?"+":"")+offset+" s from target");
}


export class MissingPanelOutput extends Error {}

// One LRU for decoded maps, sections and meshes. A new run or retry gets a
// new instance so late responses cannot repopulate an invalidated cache.
export class FrameCache {
  private entries = new Map<string,{data:MapData; size:number}>();
  private used = 0;
  slowTransfer?:boolean;
  constructor(private limit = 256 * 1024 * 1024) {}

  get(key:string) {
    const hit=this.entries.get(key);
    if (!hit) return;
    this.entries.delete(key);
    this.entries.set(key,hit);
    return hit.data;
  }

  put(key:string,data:MapData,size:number) {
    if (size>this.limit || this.entries.has(key)) return;
    while (this.used+size>this.limit || this.entries.size>=96) {
      const oldest=this.entries.keys().next().value!;
      this.used-=this.entries.get(oldest)!.size;
      this.entries.delete(oldest);
    }
    this.entries.set(key,{data,size});
    this.used+=size;
  }
}

export async function fetchMap(q: MapQuery, signal: AbortSignal, source: string, session: string, rev: number, sectionOnly = false, cache?:FrameCache) {
  signal.throwIfAborted();
  const request=mapUrl(q,sectionOnly);
  // These can change independently of the primary dataset revision.
  const key=cache && !q.analysis && !q.panelFolder && !q.comparison && !q.ensemble && !q.sectionStyle?.minus
    ? JSON.stringify([source,session,request]) : undefined;
  const hit=key && cache?.get(key);
  if (hit) return {data:{...hit,rev,server:{job:0,read:0,disk_reads:0,cached:true}},bytes:0};
  // On fast links the extra encoding costs more than the bytes saved.
  const url = request + "&shuffle=true&" + new URLSearchParams({
    delta:String(cache?.slowTransfer !== false), source_id:source, session, rev:String(rev)
  });
  const r = await fetch(url, !sectionOnly && q.analysis?{signal,method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify(q.analysis)}:{signal});
  if(q.panelFolder && r.status===204) throw new MissingPanelOutput();
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* (not JSON) */ }
    throw new Error(msg);
  }
  const buf = await r.arrayBuffer();
  const entry = performance.getEntriesByName(new URL(url, location.href).href).pop() as
    PerformanceResourceTiming | undefined;
  const data=parseMap(buf,source,session,rev,q.t,q.panelFolder);
  if(sectionOnly && !data.section) throw Error("Missing section in reply.");
  if(!sectionOnly && q.comparison?.triptych && (!data.pair || data.pair.a.values?.length!==data.layers[0].values.length ||
      data.pair.b.values?.length!==data.layers[0].values.length))
    throw new Error("Missing comparison planes. Reload from the matching atmo3d service.");
  if (key && cache && !signal.aborted) {
    // The wire header lists all buffers, including scaled int16s expanded to float32.
    const header=new DataView(buf).getUint32(0,true);
    const arrays=(data as MapData & {arrays:{shape:number[]}[]}).arrays;
    const size=arrays.reduce((n,a)=>n+4*a.shape.reduce((x,y)=>x*y,1),2*header);
    cache.put(key,data,size);
    if (entry && entry.encodedBodySize>=512*1024 && !sectionOnly && q.mode!=="scene")
      cache.slowTransfer=entry.responseEnd-entry.responseStart>100;
  }
  return { data, bytes: entry?.transferSize || Number(r.headers.get("Content-Length")) || buf.byteLength };
}

export function subscribe(url: URL, receive: (event: MessageEvent) => void, disconnected: () => void, connected?: () => void) {
  let socket: WebSocket;
  let retryTimer: number;
  let delay = 1000;
  function connect() {
    socket = new WebSocket(url);
    socket.onopen = () => { delay = 1000; connected?.(); };
    socket.onmessage = receive;
    socket.onclose = () => {
      disconnected();
      retryTimer = window.setTimeout(connect, delay);
      delay = Math.min(15000, delay * 2);
    };
  }
  connect();
  return () => {
    clearTimeout(retryTimer);
    socket.onclose = null;
    socket.close();
  };
}

/** Only the displayed map's settings cross into Figures. */
type Products = Pick<MapQuery, "comparison" | "ensemble" | "winds">;

export function figureBlocker(q?: MapQuery | null) {
  const c = q?.comparison, e = q?.ensemble;
  if (q?.overlays?.some(l => l.mask && !l.hidden)) return "Figures cannot mask one field by another. Remove or hide the masked overlays.";
  if (!c && !e) return;
  if (c && e) return "Choose either comparison or ensemble.";
  if (c?.alignment || e?.alignment) return "Figures cannot reproduce storm alignment.";
  if (q?.analysis || q?.overlays?.some(l => !l.hidden)) return "Remove analysis and overlays to save this figure.";
  if (c?.triptych) return "Show only the change to save Figures JSON.";
  if (e?.subset) return "Remove the member filter to save Figures JSON.";
  if (e?.stat === "prob" && (e.minutes || e.spatial === "circle" || e.spatial === "region"))
    return "Choose a single output and cell probability to save Figures JSON.";
}

export function mapTransfer(source: string, data: Pick<MapData, "t" | "time" | "layers">,
                            view: { x0: number; x1: number; y0: number; y1: number }, wind?: Wind,
                            selection?: {set:ParcelSet; sample:number}, styles: (ContourStyle | undefined)[] = [],
                            shown?: Products | null) {
  const c = shown?.comparison, e = shown?.ensemble;
  const probability = e?.stat === "prob";
  const fill = data.layers[0], [contour, ...more] = data.layers.filter(l=>l.kind==="contour");
  const line = (l: Layer, style?: ContourStyle) => ({ field: l.field, k: l.k, levels: l.levels?.slice(), ...style && {
    // (Figures draws on white: the map's default white stays the figure's default black; px → pt)
    color: style.color === CONTOUR_STYLE.color ? undefined : style.color, lw: style.lw * 0.75,
    neg_dashed: style.neg_dashed, clabel: style.clabel } });
  return {
    comparison: c && {source:c.run.source, t:c.t, percent:c.percent, alignment:c.alignment,
      events:c.events?.slice(), triptych:c.triptych},
    ensemble: e && {id:e.id, folders:e.folders.slice(), stat:e.stat, minimum:e.minimum,
      minimum_percent:e.stat === "count" ? undefined : e.minimumPercent,
      threshold:e.threshold, above:e.above, percentile:e.percentile, alignment:e.alignment,
      events:e.events?.slice(), subset:e.subset?.rule,
      minutes:probability ? e.minutes : undefined,
      radius:probability && e.spatial === "circle" ? e.radius ?? 1 : undefined,
      region:probability && e.spatial === "region" ? e.box?.slice() : undefined},
    analysis:fill.analysis && structuredClone(fill.analysis), version: 1, source, t: data.t, time: data.time,
    box: [view.x0, view.x1, view.y0, view.y1],
    fill: { cmap: fill.cmap, field: fill.field, k: fill.k, lo: fill.lo, hi: fill.hi, log: fill.log !== undefined || undefined },
    wind, winds: wind && shown?.winds,
    parcels:selection && {ids:selection.set.ids.slice(),name:selection.set.name,
      selected:selection.set.time,sample:selection.sample},
    overlays:data.layers.slice(1).filter(l=>l.kind==="fill").map(l=>({
      field:l.field, k:l.k, cmap:l.cmap, lo:l.lo, hi:l.hi, log:l.log!==undefined || undefined, opacity:l.opacity,
    })),
    contour: contour && line(contour, styles[0]),
    contours: more.length ? more.map((l, i) => line(l, styles[i + 1])) : undefined,
  };
}

export function download(name: string, blob: Blob) {
  const link = document.createElement("a");
  link.download = name;
  link.href = URL.createObjectURL(blob);
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export function ensembleUrl(q:MapQuery,source:string) {
  const {ensemble,t,fill,fk,maxpix}=q;
  return mapUrl({ensemble,t,fill,fk,maxpix,contour:"",ck:0,levels:""})+
    "&"+new URLSearchParams({netcdf:"true",source_id:source});
}
