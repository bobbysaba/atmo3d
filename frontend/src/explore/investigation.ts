import type {MapQuery,RunInfo} from "../shared/api";
import type {StreamSelection} from "./StreamlineCard";
import {parcelColors} from "../shared/parcelData";
import type {MapLabel} from "../shared/map";
import type {Chart} from "./Regional";
import {plotKinds} from "./Distribution";
import type {Sample,SoundingOptions} from "./Soundings";

type Investigation=Pick<MapQuery,"comparison"|"ensemble"> & {
  parcelCard?:{ids:(number|null)[];field:string}; streamCard?:StreamSelection;
  labels?:MapLabel[]; dockedLegends?:boolean; separateLegends?:boolean;
  times:number[]; regionGroup?:"B"; region?:Sample["box"]; samples:Sample[]; soundings:boolean; soundingOptions?:SoundingOptions; charts:Chart[];
};
const array=(a:unknown):a is unknown[]=>Array.isArray(a);
const numbers=(a:unknown)=>array(a) && a.every(Number.isFinite);
const samples=(a:unknown)=>array(a) && a.every(x=>x===null || Number.isFinite(x));
const labels=(a:unknown)=>array(a) && a.every(x=>x===null || typeof x==="string");
const event=(i:number|undefined,n:number)=>i===undefined || (Number.isInteger(i) && i>=0 && i<n);

function validChart(c:Chart,run:RunInfo) {
  if(!Number.isSafeInteger(c.id) || typeof c.title!=="string") return false;
  if("data" in c) {
    if(c.kind!==undefined && !plotKinds.includes(c.kind)) return false;
    const d=c.data;
    return d.n===0 || (Number.isInteger(d.n) && d.n>0 && [d.mean,d.std,d.lo,d.hi].every(Number.isFinite) &&
      [d.span,d.quartiles,d.whiskers,d.edges,d.counts,d.density,d.cdf].every(numbers) &&
      d.span.length===2 && d.quartiles.length===3 && d.whiskers.length===2 && d.edges.length===d.counts.length+1);
  }
  const {values,pair:p,lines:l}=c;
  const profile=c.profile || p?.profile;
  if(!samples(values) || (profile && !run.z) || values.length>run.times.length*(profile?run.nk:1)) return false;
  if(p) return !l && [p.a,p.b].every(a=>samples(a) && a.length===values.length) && labels(p.matches) &&
    typeof p.operation==="string" && typeof p.path==="string" && event(p.event,run.times.length);
  return !l || (Array.isArray(l.paths) && l.paths.every(s=>typeof s==="string") &&
    Array.isArray(l.members) && l.members.length===l.paths.length && l.members.every(samples) &&
    Array.isArray(l.matches) && l.matches.length===l.paths.length && l.matches.every(labels) &&
    numbers(l.counts) && samples(l.low) && samples(l.high) && event(l.event,run.times.length));
}

export function validateInvestigation(s:Investigation,run:RunInfo) {
  const [left,right,bottom,top]=run.extent;
  const box=(b:Sample["box"])=>b===undefined || (numbers(b) && b.length===4 &&
    left<=b[0] && b[0]<b[1] && b[1]<=right && bottom<=b[2] && b[2]<b[3] && b[3]<=top);
  const timedLabels=Array.isArray(s.labels) && s.labels.some(p=>p?.t!==undefined);
  if(typeof s.soundings!=="boolean" || !numbers(s.times) ||
    ((timedLabels || s.samples?.length || s.charts?.length || s.comparison || s.ensemble) &&
      !s.times.every((v,i)=>run.times[i]===v))) throw Error("Saved output times changed. Open the matching run.");
  const validGroup=(g:unknown)=>g===undefined || g==="B";
  if([s.dockedLegends,s.separateLegends].some(v=>v!==undefined && typeof v!=="boolean") ||
    (s.labels!==undefined && (!Array.isArray(s.labels) || !s.labels.every(p=>p && typeof p.text==="string" &&
      p.text.trim() && p.text.length<=100 && validGroup(p.group) && event(p.t,s.times.length) &&
      Number.isFinite(p.x) && p.x>=left && p.x<=right && Number.isFinite(p.y) && p.y>=bottom && p.y<=top))))
    throw Error("Invalid saved map labels or colourbars.");
  if(!validGroup(s.regionGroup) || !box(s.region) || !Array.isArray(s.samples) || s.samples.length>4 || (s.samples.length && !run.capabilities.soundings) ||
    !s.samples.every(p=>(p.mode===undefined || p.mode==="live" || (p.mode==="storm" && !!run.track_metrics)) && validGroup(p.group) && Number.isFinite(p.x) && Number.isFinite(p.y) && p.x>=left && p.x<=right && p.y>=bottom && p.y<=top && Number.isInteger(p.t) && event(p.t,s.times.length) && box(p.box)) ||
    !Array.isArray(s.charts) || !s.charts.every(c=>validChart(c,run))) throw Error("Invalid saved region, sounding or plot.");
  const opts=s.soundingOptions;
  if(opts!==undefined && (!opts || !opts.limits || typeof opts.limits!=="object" || !["Both","Plots","Parameters"].includes(opts.display) || !["sb","ml","mu"].includes(opts.parcel) ||
    !["rm","lm","mean","domain","track"].includes(opts.storm) || !["m/s","kt"].includes(opts.units) ||
    typeof opts.common!=="boolean" || typeof opts.pressure!=="boolean" || !["undefined","boolean"].includes(typeof opts.base) ||
    Object.entries(opts.limits).some(([key,b])=>!["skew","hodo"].includes(key) || !numbers(b) || b.length!==4)))
    throw Error("Invalid saved sounding controls.");
  const {comparison:c,ensemble:e}=s;
  if(e?.subset) JSON.parse(e.subset.rule);
  if((c && e) || (c && (typeof c.run.path!=="string" || !numbers(c.run.times) || !event(c.t,c.run.times.length) ||
    typeof c.percent!=="boolean")) || (e && (!Array.isArray(e.folders) || typeof e.stat!=="string" || ![e.minimum,e.threshold,e.percentile].every(Number.isFinite) || !e.folders.every(p=>typeof p==="string") ||
    !Array.isArray(e.labels) || !e.labels.every(labels) || e.labels.length!==e.folders.length ||
    (e.subset && (typeof e.subset.title!=="string" || typeof e.subset.rule!=="string"))))) throw Error("Invalid saved comparison or ensemble.");
  const events=c?.events??e?.events;
  const lengths=[s.times.length,...(c?[c.run.times.length]:e?.labels?.map(a=>a.length)??[])];
  if(events && (!Array.isArray(events) || events.length!==lengths.length || !events.every((t,i)=>event(t,lengths[i]))))
    throw Error("Invalid saved event times.");
}

/** Keep an alignment only when both datasets and the active service handle still match. */
export function liveAlignment(s:Investigation,current:MapQuery) {
  const {comparison:c,ensemble:e}=s;
  return !!((c?.alignment && c.alignment===current.comparison?.alignment &&
    c.run.source===current.comparison.run.source && c.run.path===current.comparison.run.path) ||
    (e?.alignment && e.alignment===current.ensemble?.alignment && e.id===current.ensemble.id &&
      JSON.stringify(e.folders)===JSON.stringify(current.ensemble.folders)));
}

// Service IDs expire. Reopen catalog paths, then bind the saved choices to fresh IDs.
export async function reopen(s:Investigation,run:RunInfo,q:MapQuery,signal:AbortSignal,current?:MapQuery) {
  validateInvestigation(s,run);
  if(s.parcelCard!==undefined) {
    const ids=s.parcelCard?.ids;
    const allowed=new Set(q.parcels?.sets.flatMap(set=>set.ids));
    if(!q.scene || !Array.isArray(ids) || !ids.length || ids.length>parcelColors.length ||
      new Set(ids).size!==ids.length || !ids.every((id,i)=>id===null?i===0:allowed.has(id)) ||
      typeof s.parcelCard.field!=="string" || !s.parcelCard.field)
      throw Error("Invalid saved parcel card.");
  }
  if(s.streamCard!==undefined) {
    const {pick,pins,field}=s.streamCard??{};
    const seed=(v:unknown)=>Array.isArray(v) && v.length===3 && v.every(Number.isFinite);
    if(!q.scene || !q.stream || (pick!==undefined && !seed(pick)) || !Array.isArray(pins) ||
      pins.length>parcelColors.length-1 || !pins.every(p=>seed(p?.seed) && parcelColors.indexOf(p.color)>0) ||
      new Set(pins.map(p=>p.color)).size!==pins.length ||
      !(field==="_speed" || field==="_ws" || run.fields.some(f=>f.ndim===3 && f.name===field)))
      throw Error("Invalid saved streamline card.");
  }
  const {comparison:c,ensemble:e}=s;
  if(!c && !e) return;
  if(c?.triptych && (q.mode!=="map" || q.scene)) throw Error("Invalid saved comparison layout.");
  if(current && liveAlignment(s,current)) {
    if(c) q.comparison={...c,run:current.comparison!.run};
    if(e) q.ensemble={...e,labels:current.ensemble!.labels};
    return;
  }
  const get=async(url:string,init?:RequestInit)=>{
    const response=await fetch(url,{...init,signal});
    const result=await response.json();
    if(!response.ok) throw Error(typeof result.detail==="string"?result.detail:"Could not restore datasets.");
    return result;
  };
  const catalog=await get("api/datasets");
  const missing=(c?[c.run.path]:e!.folders).filter(p=>!catalog.paths.includes(p));
  if(missing.length) throw Error("Unavailable saved datasets: "+missing.join(", "));
  if(c) {
    const ref:RunInfo=await get("api/reference?"+new URLSearchParams({source_id:run.source,folder:c.run.path}),{method:"POST"});
    if(!c.run.times.every((v,i)=>ref.times[i]===v)) throw Error("Reference output times changed.");
    q.comparison={...c,run:ref,alignment:undefined};
    if(q.sectionStyle?.minus?.source) q.sectionStyle.minus.source=ref.source;
  } else if(e) {
    const group=await get("api/ensemble?source_id="+encodeURIComponent(run.source),{method:"POST",
      headers:{"Content-Type":"application/json"},body:JSON.stringify(e.folders)});
    if(e.labels?.some((row,j)=>row.some((v,i)=>group.labels[j]?.[i]!==v))) throw Error("Ensemble output times changed.");
    q.ensemble={...e,id:group.id,labels:group.labels,alignment:undefined,trackSummary:undefined};
  }
}
