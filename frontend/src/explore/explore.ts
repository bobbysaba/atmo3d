import type {Track} from "./Tracking";
import { validMask } from "../shared/masks";
import { hasVolumes, MAX_CONTOURS, MAX_WINDS, palettes, windList, type Overlay, type ParcelSet, type ParcelRule, type Surface } from "../shared/api";
import type { MapQuery, RunInfo } from "../shared/api";
import { clampLevel, validLevel, type Level } from "../shared/level";
import type { View } from "../shared/map";
import { MAX_PANELS, validLayout, type SavedLayout } from "./workspace";

export function validRule(r:ParcelRule) {
  return !!r && [r.x,r.y,r.radius,r.bottom,r.top].every(Number.isFinite) && r.radius>0 && r.bottom<=r.top &&
    (r.first===undefined || typeof r.first==="boolean") &&
    (r.shape===undefined || ["disc","sphere","box"].includes(r.shape)) &&
    (r.half_y===undefined || (Number.isFinite(r.half_y) && r.half_y>0)) &&
    (r.center_z===undefined || Number.isFinite(r.center_z)) &&
    (r.sampling===undefined || ["stride","random"].includes(r.sampling)) &&
    (r.seed===undefined || (Number.isInteger(r.seed) && r.seed>=0 && r.seed<=4294967295)) &&
    Number.isInteger(r.cap) && r.cap>=0 && r.cap<=10000 && Array.isArray(r.where) && r.where.length<=8 &&
    r.where.every(c=>c && typeof c.var==="string" && !!c.var && c.var!=="mtime" &&
      (c.min===null || Number.isFinite(c.min)) && (c.max===null || Number.isFinite(c.max)) &&
      (c.min!==null || c.max!==null) && (c.min===null || c.max===null || c.min<=c.max));
}

export function validSet(p:ParcelSet) {
  return p && typeof p.name==="string" && Number.isFinite(p.time) &&
        Array.isArray(p.ids) && p.ids.length>0 && p.ids.length<=10000 && new Set(p.ids).size===p.ids.length &&
        p.ids.every(id=>Number.isSafeInteger(id) && id>=0) &&
        Number.isSafeInteger(p.matched) && p.matched>=p.ids.length && (p.rule===undefined || validRule(p.rule));
}

type Run = Partial<Pick<RunInfo,"storm_winds"|"track_metrics"|"extent"|"streamlines"|"scene_layers">> & Pick<RunInfo, "native_parcels" | "wind_frames" | "vectors" | "path" | "model" | "times" | "nk" | "z" | "fields">;
export type Camera = { position: number[]; target: number[] };

type Storms = {following?:boolean;active:number;tracks:Track[];times:number[]};

function validStorms(s:Storms, run:Run) {
  if (!run.track_metrics || !run.extent || !s || !Array.isArray(s.tracks) || (s.following!==undefined && typeof s.following!=="boolean") ||
      !Number.isInteger(s.active) || !s.tracks[s.active] || !Array.isArray(s.times) ||
      !s.times.every((time,i)=>time===run.times[i])) return false;
  const [a,b,c,d]=run.extent;
  return s.tracks.every(track=>track && typeof track==="object" && !Array.isArray(track) &&
    Object.entries(track).every(([key,p])=>{
      const t=Number(key);
      return Number.isInteger(t) && String(t)===key && t>=0 && t<s.times.length &&
        p && (p.source==="manual" || p.source==="auto" || p.source==="loaded") &&
        Number.isFinite(p.x) && Number.isFinite(p.y) && a<=p.x && p.x<=b && c<=p.y && p.y<=d &&
        (p.motion===undefined || ((track[t-1] || track[t+1]) && Array.isArray(p.motion) &&
          p.motion.length===2 && p.motion.every(Number.isFinite)));
    }));
}

/** Absent (the default look) or a complete style: hex colour, a width in px, two switches. */
export function validContourStyle(c: unknown) {
  if (c === undefined) return true;
  const x = c as Record<string, unknown>;
  return typeof c === "object" && c !== null && Object.keys(x).length === 4 &&
    typeof x.color === "string" && /^#[0-9a-fA-F]{6}$/.test(x.color) &&
    typeof x.lw === "number" && x.lw > 0 && x.lw <= 10 &&
    typeof x.neg_dashed === "boolean" && typeof x.clabel === "boolean";
}

/** Absent (native cells), or a whole number of filled-contour bands from 5 to 40. */
export const validBands = (b: unknown) => b === undefined || (Number.isInteger(b) && (b as number) >= 5 && (b as number) <= 40);

/** Absent, or up to four further contours after a first one, each on a 3D field. */
export function validContours(list: unknown, first: string, run: Pick<Run, "fields" | "nk">) {
  if (list === undefined) return true;
  return !!first && Array.isArray(list) && list.length >= 1 && list.length <= MAX_CONTOURS - 1 &&
    list.every(c => c && typeof c === "object" && Object.keys(c).every(k => ["field", "k", "levels", "style"].includes(k)) &&
      run.fields.some(f => f.ndim === 3 && f.name === c.field) && validLevel(c.k, run.nk) &&
      typeof c.levels === "string" && validLevels(c.levels) && validContourStyle(c.style));
}

const levelZ = (run: Run, k: Level) => typeof k === "number" ? run.z?.[k] : undefined;

export function settings(run: Run, q: MapQuery, view: View, camera?: Camera, storms?:Storms, layout?:SavedLayout) {
  return {
    storms, layout, atmo3d_explore: 1, path: run.path, model: run.model, time: run.times[q.t],
    mode: q.mode ?? "map", fill: q.fill, fk: q.fk, fz: levelZ(run, q.fk),
    contour: q.contour, ck: q.ck, cz: levelZ(run, q.ck), levels: q.levels, contourStyle: q.contourStyle, contours: q.contours, bands: q.bands,
    scene:q.scene, sceneBox:q.scene || q.mode==="scene"?q.sceneBox:undefined, volume:q.volume, ztop:q.ztop, exag:q.exag, floorZ:q.floorZ, arrows:q.arrows, res:q.res, arrowRef:q.arrowRef, stream:q.stream, parcels:q.parcels, cmap: q.cmap, log: q.log, wind:q.wind, winds:q.winds, overlays:q.overlays, floor:q.floor, surfaces:q.surfaces,
    analysis:q.analysis, bounds: q.bounds, primaryStorm:q.primaryStorm, second: q.second, extra: q.extra, relative:q.relative, line: q.line, cuts:q.line && q.cuts, section: q.line && q.section, sectionStyle: q.line && q.sectionStyle, iso: q.iso ?? 10, sigma: q.sigma ?? 0.5,
    box: [view.x0, view.x1, view.y0, view.y1], camera,
  };
}

export function validLevels(text: string) {
  if (!text.trim() || text.trim().toLowerCase() === "auto") return true;
  const range = text.includes(":");
  const parts = text.split(range ? ":" : /[,;]/);
  if (!parts.every(p => p.trim() && Number.isFinite(Number(p)))) return false;
  if (!range) return true;
  const [a, b, step] = parts.map(Number);
  return parts.length === 3 && (b - a) / step >= 0 && (b - a) / step < 10000;
}

/** A session saved for another dataset, made to fit `run`: nearest time and heights,
 * without its storms, parcel sets, section tracking and swath (which belong to the
 * original outputs). The original file is not changed. Returns the notes to show. */
type Saved = Record<string, any>; // (an Explore file as parsed, before validation)
export function rebind(s: Saved, run: Run) {
  const notes: string[] = [];
  const near = (a: number[], v: number) => a.reduce((b, x, i) => Math.abs(x - v) < Math.abs(a[b] - v) ? i : b, 0);
  const out: Saved = { ...s, path: run.path, model: run.model };
  if (!run.times.includes(s.time)) { out.time = run.times[near(run.times, Number(s.time) || 0)]; notes.push("nearest output time"); }
  for (const [k, z] of [["fk", "fz"], ["ck", "cz"]] as const) if (typeof s[k] === "string") delete out[z];
  else if (run.z && Number.isFinite(s[z])) {
    out[k] = near(run.z, s[z]); out[z] = run.z[out[k]];
  } else if (!run.z) { out[k] = Math.min(Number(s[k]) || 0, run.nk - 1); delete out[z]; }
  const clamp = (k: Level) => clampLevel(typeof k === "string" ? k : Math.trunc(k) || 0, run.nk);
  const lines = (list?: Saved[]) => list?.map(c => ({ ...c, k: clamp(c.k) }));
  const winds = (l: Saved) => ({ wind: l.wind && { ...l.wind, k: clamp(l.wind.k) }, winds: lines(l.winds) });
  const item = (p: Saved) => p && { ...p, k: clamp(p.k), storm: undefined, offset: undefined, hold: undefined, timeGroup: undefined, panelEvents: undefined, layers:p.layers && {...p.layers,ck:clamp(p.layers.ck),contours:lines(p.layers.contours),...winds(p.layers),analysis:p.layers.analysis?.reduce?undefined:p.layers.analysis} };
  if (s.storms || s.parcels || s.relative || s.primaryStorm !== undefined) notes.push("storms, parcel sets and storm-following left out");
  if (s.analysis?.reduce) notes.push("swath left out");
  Object.assign(out, { storms: undefined, parcels: undefined, relative: undefined, primaryStorm: undefined,
    analysis: s.analysis?.reduce ? undefined : s.analysis, second: item(s.second), extra: s.extra?.map(item),
    overlays: s.overlays?.map((o: Saved) => ({ ...o, k: clamp(o.k) })), contours: lines(s.contours), ...winds(s),
    sectionStyle: s.sectionStyle && { ...s.sectionStyle, minus: undefined } });
  return { saved: out, notes };
}

export function restore(text: string, run: Run, maxpix: number, rebound = false): { query: MapQuery; camera?: Camera; storms?:Storms; layout?:SavedLayout; notes?: string[] } {
  let s = JSON.parse(text), notes: string[] | undefined;
  if (rebound && s?.atmo3d_explore === 1) ({ saved: s, notes } = rebind(s, run));
  if (s?.atmo3d_explore !== 1) throw new Error("Expected Explore settings version 1.");
  if (s.path !== run.path || s.model !== run.model) throw new Error("Open the saved run first: " + s.path, { cause: "other-run" });
  const t = run.times.indexOf(s.time);
  if (t < 0) throw new Error("Saved time unavailable. Refresh the run.");
  if (s.storms!==undefined && !validStorms(s.storms,run))
    throw new Error("Invalid track or changed output times. Open the matching run.");
  const frames=run.storm_winds && s.storms?[...(run.wind_frames??[]),"storm"]:run.wind_frames;
  const sets = s.parcels?.sets;
  if (s.parcels !== undefined && (!run.native_parcels || !Array.isArray(sets) ||
      !Number.isInteger(s.parcels.active) || !sets[s.parcels.active] ||
      !sets.every(validSet)))
    throw new Error("Unavailable or invalid native parcel selection.");
  const { iso = 10, sigma = 0 } = s;
  if (!Number.isFinite(iso) || !Number.isFinite(sigma) || sigma < 0 || sigma > 5)
    throw new Error("Invalid surface threshold or smoothing.");
  if (s.res!==undefined && !(Number.isInteger(s.res) && s.res>=1 && s.res<=8)) throw new Error("Invalid surface resolution.");
  const { mode, fill, fk, contour, ck, levels, box, camera } = s;
  const scene = mode === "scene" || s.scene === true;
  if ((s.scene !== undefined && typeof s.scene !== "boolean") ||
      (scene && (!hasVolumes(run) || (!contour && !s.surfaces?.length))) || !["map", "linked", "scene"].includes(mode) ||
      !run.fields.some(f => f.name === fill) ||
      !((mode === "map" || (mode === "linked" && s.second) || (mode === "scene" && s.surfaces?.length)) && contour === "" || run.fields.some(f => f.name === contour && f.ndim === 3)))
    throw new Error("Saved display mode or field unavailable.");
  const level = (k: Level, z: number) => validLevel(k, run.nk) && (typeof k === "string" ? z === undefined : run.z ? Number.isFinite(z) && run.z[k] === z : z === undefined);
  if (!level(fk, s.fz) || !level(ck, s.cz)) throw new Error("Saved model levels unavailable.");
  if (typeof levels !== "string" || !validLevels(levels)) throw new Error("Invalid contour levels.");
  if (!validContourStyle(s.contourStyle)) throw new Error("Invalid contour style.");
  if (!validContours(s.contours, contour, run)) throw new Error("Invalid further contours.");
  if (!validBands(s.bands)) throw new Error("Invalid filled-contour bands.");
  const vector = (a: unknown, n: number) => Array.isArray(a) && a.length === n && a.every(Number.isFinite);
  for(const a of [s.analysis,s.second?.layers?.analysis,...(Array.isArray(s.extra)?s.extra.map((p:MapQuery["second"])=>p?.layers?.analysis):[])]) {
    if(a===undefined) continue;
    const w=a?.reduce;
    if(!run.z || typeof a?.expr!=="string" || a.expr.length>500 || typeof a.units!=="string" ||
       a.units.length>64 || (!a.expr.trim() && !w) || (w!==undefined && (!w ||
       !["max","min","mean","sum"].includes(w.op) || !run.times.includes(w.t0) ||
       !run.times.includes(w.t1) || w.t0>w.t1 || !Number.isSafeInteger(w.every) || w.every<1)))
      throw new Error("Invalid fill analysis or unavailable time window.");
  }
  if (s.sceneBox !== undefined) {
    const b=s.sceneBox, e=run.extent;
    if(!scene || !e || !vector(b,4) || !(e[0]<=b[0] && b[0]<b[1] && b[1]<=e[1] &&
      e[2]<=b[2] && b[2]<b[3] && b[3]<=e[3])) throw Error("Invalid 3D area.");
  }
  const within = (v: unknown, lo: number, hi: number) => v === undefined || (Number.isFinite(v) && (v as number) >= lo && (v as number) <= hi);
  if (!within(s.ztop, 1, 40) || !within(s.exag, 0.1, 20) || !within(s.floorZ, 0, 40)) throw new Error("Invalid 3D heights.");
  if (s.stream !== undefined) {
    const flow=s.stream, e=run.extent, b=flow?.box;
    if (!flow || !run.streamlines || !frames?.includes(flow.frame) ||
        !Number.isInteger(flow.n) || flow.n<2 || flow.n>24 || !Number.isFinite(flow.z) || flow.z<0 || flow.z>(s.ztop ?? 15) ||
        (b!==undefined && (!e || !vector(b,4) || !(e[0]<=b[0] && b[0]<b[1] && b[1]<=e[1] &&
          e[2]<=b[2] && b[2]<b[3] && b[3]<=e[3]))))
      throw new Error("Invalid streamline settings or seed region.");
  }
  const validBounds = (v?: number[]) => v === undefined ||
    (vector(v, 2) && v[0] < v[1] && Number.isFinite(v[1] - v[0]));
  const validPalette = (name?:string) => name === undefined || palettes.includes(name);
  const validLog = (v?: boolean) => v === undefined || typeof v === "boolean";
  const validPanel = (item: { field: string; k: Level; bounds?: number[]; cmap?: string; log?: boolean }) => item && validPalette(item.cmap) && validLog(item.log) &&
    run.fields.some(f => f.name === item.field) && validLevel(item.k, run.nk) && validBounds(item.bounds);
  const opacity = (v: number) => Number.isFinite(v) && v >= 0 && v <= 1;
  const validOverlayMask = (o: Overlay) => o.mask === undefined || validMask(o.mask, run.fields, run.nk);
  if (s.volume !== undefined && (!run.scene_layers || !s.volume || !opacity(s.volume.opacity) || !validPalette(s.volume.cmap) || !validBounds(s.volume.range) ||
      !run.fields.some(f=>f.ndim===3 && f.name===s.volume.field))) throw new Error("Invalid volume settings.");
  const validRef=(ref:unknown)=>ref===undefined || (typeof ref==="number" && Number.isFinite(ref) && ref>=0.01);
  if(!validRef(s.arrowRef)) throw new Error("Invalid surface wind reference speed.");
  if (s.arrows !== undefined && (!run.scene_layers || !frames?.includes(s.arrows)))
    throw new Error("Unavailable surface wind frame.");
  if (s.overlays !== undefined && (!Array.isArray(s.overlays) || s.overlays.length > 5 ||
    !s.overlays.every((o: Overlay) => validPanel(o) && opacity(o.opacity) && typeof o.hidden === "boolean" && validOverlayMask(o))))
    throw new Error("Invalid fill overlays.");
  if (s.floor !== undefined && !run.fields.some(f=>f.name===s.floor))
    throw new Error("Invalid floor field.");
  if (s.surfaces !== undefined && (!hasVolumes(run) || !Array.isArray(s.surfaces) || !s.surfaces.length || s.surfaces.length > 3 ||
    !s.surfaces.every((o: Surface) => o && run.fields.some(f => f.ndim === 3 && f.name === o.field) &&
      opacity(o.opacity) && Number.isFinite(o.iso) && typeof o.color === "string" && /^#[a-f0-9]{6}$/i.test(o.color) &&
      (o.mask === undefined || validMask({ ...o.mask, k: 0 }, run.fields.filter(f => f.ndim === 3 || f.ndim === 2), 1)))))
    throw new Error("Invalid surfaces.");
  const holders: Saved[] = [s,s.second?.layers,...(Array.isArray(s.extra)?s.extra.map((p:MapQuery["second"])=>p?.layers):[])].filter(Boolean);
  if (holders.some(l => l.winds!==undefined && (!l.wind || !Array.isArray(l.winds) || !l.winds.length || l.winds.length>=MAX_WINDS)))
    throw new Error("Invalid further wind settings.");
  for (const wind of holders.flatMap(l => l.winds ? windList(l) : [l.wind]))
    if (wind !== undefined && (!wind || !frames?.includes(wind.frame) ||
    !(wind.vector===undefined ? validRef(wind.ref) :
      run.vectors?.some(v=>v.key===wind.vector) && wind.frame!=="storm" && wind.style!=="barbs" &&
      (wind.ref===undefined || (Number.isFinite(wind.ref) && wind.ref>0))) ||
    (wind.color!==undefined && !(typeof wind.color==="string" && /^#[a-f0-9]{6}$/i.test(wind.color))) ||
    (wind.density!==undefined && !(Number.isFinite(wind.density) && wind.density>=.25 && wind.density<=4)) ||
    !["arrows","barbs","streamlines"].includes(wind.style) ||
    !validLevel(wind.k, run.nk) || wind.k === "max" || wind.k === "min")) throw new Error("Invalid wind settings.");
  if (!validPalette(s.cmap) || !validLog(s.log) || !validBounds(s.bounds)) throw new Error("Invalid fill bounds.");
  if ((s.second !== undefined && (mode !== "linked" || !validPanel(s.second))) ||
      (s.extra !== undefined && (mode !== "linked" || !Array.isArray(s.extra) ||
        s.extra.length < 1 || s.extra.length > 2 || !s.extra.every(validPanel))))
    throw new Error("Saved linked fields or scales unavailable.");
  const linked = [s.second,...s.extra??[]].filter(Boolean);
  if(s.primaryStorm!==undefined && (mode!=="linked" || !Number.isInteger(s.primaryStorm) || !s.storms?.tracks[s.primaryStorm]))
    throw new Error("Invalid primary storm.");
  const timePeer=linked.find(p=>p.timeGroup), extentPeer=linked.find(p=>p.extentGroup);
  for(const item of linked) {
    if((item.timeGroup!==undefined && (item.timeGroup!=="B" || item.hold===undefined || item.hold!==timePeer.hold)) ||
       (item.extentGroup!==undefined && (item.extentGroup!=="B" || !item.view || JSON.stringify(item.view)!==JSON.stringify(extentPeer.view))) ||
       (item.selectionGroup!==undefined && item.selectionGroup!=="B"))
      throw new Error("Invalid linked map group.");
    if(item.folder!==undefined && (typeof item.folder!=="string" || !item.folder.trim() || !run.z))
      throw new Error("Invalid linked dataset.");
    if((item.panelEvents!==undefined && (!item.folder || !vector(item.panelEvents,2) || !run.times.includes(item.panelEvents[0]))) ||
       (item.panelTolerance!==undefined && (!item.folder || !Number.isFinite(item.panelTolerance) || item.panelTolerance<0)))
      throw new Error("Invalid linked dataset time matching.");
    if(item.scaleGroup!==undefined && item.scaleGroup!=="A" && item.scaleGroup!=="B")
      throw new Error("Invalid colour scale group.");
    const layers=item.layers;
    if(layers!==undefined && (!layers || Object.keys(layers).some(key=>!["contour","ck","levels","contourStyle","contours","analysis","overlays","wind","winds","bands"].includes(key)) ||
      !validContourStyle(layers.contourStyle) || !validBands(layers.bands) || !validContours(layers.contours, layers.contour, run) ||
      typeof layers.levels!=="string" || !validLevels(layers.levels) ||
      !validLevel(layers.ck, run.nk) ||
      (layers.contour!=="" && !run.fields.some(f=>f.ndim===3 && f.name===layers.contour)) ||
      (layers.overlays!==undefined && (!Array.isArray(layers.overlays) || layers.overlays.length>5 ||
       !layers.overlays.every((o:Overlay)=>validPanel(o) && opacity(o.opacity) && typeof o.hidden==="boolean" && validOverlayMask(o))))))
      throw Error("Invalid linked layers.");
    if ((item.view!==undefined && (!vector(item.view,4) || !(item.view[0]<item.view[1] && item.view[2]<item.view[3]))) ||
        (item.cursor!==undefined && item.cursor!==false && item.cursor!=="B"))
      throw new Error("Invalid linked map window.");
    if ((item.storm!==undefined && (!Number.isInteger(item.storm) || !s.storms?.tracks[item.storm])) ||
        (item.offset!==undefined && (!s.storms || !vector(item.offset,2))))
      throw new Error("Invalid linked storm settings.");
    if ((item.dt!==undefined && (!Number.isInteger(item.dt) || Math.abs(item.dt)>=run.times.length)) ||
        (item.hold!==undefined && (!Number.isInteger(item.hold) || item.hold<0 || item.hold>=run.times.length)) ||
        (item.dt!==undefined && item.hold!==undefined))
      throw new Error("Invalid linked time settings.");
  }
  if(s.relative!==undefined && (!s.storms || !s.line || !Number.isInteger(s.relative?.panel) ||
     s.relative.panel<0 || s.relative.panel>linked.length || !vector(s.relative.origin,2)))
    throw new Error("Invalid storm-relative section.");
  if (s.line !== undefined && (!hasVolumes(run) || !vector(s.line, 4) ||
      (s.line[0] === s.line[2] && s.line[1] === s.line[3]))) throw new Error("Invalid transect.");
  if(s.cuts!==undefined && (!s.line || !Array.isArray(s.cuts) || s.cuts.length>3 ||
      s.cuts.some((l:number[])=>!vector(l,4) || (l[0]===l[2] && l[1]===l[3]))))
    throw Error("Invalid additional transects.");
  // Documents from before the section field sectioned the contour.
  const section = s.line === undefined ? undefined : s.section ?? contour;
  if (section !== undefined && !run.fields.some(f => f.name === section && f.ndim === 3))
    throw new Error(`Saved section field ${section ? JSON.stringify(section) : "(none)"} is not an available 3D field.`);
  const sectionStyle = s.line === undefined ? undefined : s.sectionStyle;
  if (sectionStyle !== undefined) {
    const three = (f: unknown) => run.fields.some(x => x.name === f && x.ndim === 3);
    const span = (a: unknown, b: unknown) => (a === undefined) === (b === undefined) &&
      (a === undefined || (Number.isFinite(a) && Number.isFinite(b) && (a as number) < (b as number)));
    if (typeof sectionStyle !== "object" || !span(sectionStyle.low, sectionStyle.high) ||
        (sectionStyle.bottom !== undefined && !Number.isFinite(sectionStyle.bottom)) ||
        (sectionStyle.top !== undefined && !Number.isFinite(sectionStyle.top)) ||
        ![...sectionStyle.fills ?? [], ...sectionStyle.contours ?? []].every((l: {field: unknown}) => three(l.field)) ||
        ![sectionStyle.mask, ...(sectionStyle.fills ?? []).map((l: {mask?: unknown}) => l.mask)].every((m: object | undefined) =>
          m === undefined || validMask({ ...m, k: 0 }, run.fields.filter(f => f.ndim === 3), 1)) ||
        (sectionStyle.minus && (sectionStyle.minus.source!==undefined ? !s.investigation?.comparison || sectionStyle.minus.source!==s.investigation.comparison.run.source : !(Number.isInteger(sectionStyle.minus.t) && sectionStyle.minus.t >= 0 && sectionStyle.minus.t < run.times.length))))
      throw new Error("Invalid or unavailable section layers.");
  }
  const mapCount = mode === "linked" ? 2 + (s.extra?.length ?? 0) : 1;
  if (s.layout !== undefined && !validLayout(s.layout, mapCount)) throw new Error("Invalid panel layout.");
  if (!vector(box, 4) || box[0] >= box[1] || box[2] >= box[3]) throw new Error("Invalid map bounds.");
  if (scene && (mapCount >= MAX_PANELS || (s.layout?.order?.length >= MAX_PANELS && !s.layout.order.includes("scene"))))
    throw new Error("No room for a 3D view. Four views at most.");
  if (scene && (!vector(camera?.position, 3) || !vector(camera?.target, 3)))
    throw new Error("Invalid 3D camera.");
  return { notes, storms:s.storms, layout:s.layout, query: { mode, scene:s.scene, sceneBox:s.sceneBox, analysis:s.analysis, volume:s.volume, ztop:s.ztop, exag:s.exag, floorZ:s.floorZ, arrows:s.arrows, arrowRef:s.arrowRef, stream:s.stream, parcels:s.parcels, cmap:s.cmap, log:s.log, wind:s.wind, winds:s.winds, overlays:s.overlays, floor:s.floor, surfaces:s.surfaces, bounds: s.bounds, primaryStorm:s.primaryStorm, second: s.second, extra: s.extra, relative:s.relative, line: s.line, cuts:s.cuts, section, sectionStyle, iso, sigma, res:s.res, t, fill, fk, contour, ck, levels, contourStyle:s.contourStyle, contours:s.contours, bands:s.bands, view: box, maxpix },
    camera: scene ? camera : undefined };
}
