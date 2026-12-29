import { unpack, type ParcelSet } from "./api";

export type History = {
  available?:Record<string,string>; budget?:Record<string,string>; terms?:Record<string,string>; ids:number[]; times:number[]; units:Record<string,string>; arr:Record<string,Float32Array>;
};

export async function request(path:string, body:object, signal:AbortSignal) {
  const response = await fetch("api/parcels/"+path,{method:"POST",signal,
    headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  if (!response.ok) {
    const detail = (await response.json()).detail;
    throw new Error(typeof detail==="string"?detail:"Invalid parcel request");
  }
  return response;
}

export async function history(source:string, set:ParcelSet, signal:AbortSignal):Promise<History> {
  const result = await request("history",{source,ids:set.ids},signal);
  const {head,arr} = unpack(await result.arrayBuffer());
  if (head.source!==source || JSON.stringify(head.ids)!==JSON.stringify(set.ids))
    throw new Error("Parcel history does not match the selected run and IDs.");
  return {...head,arr};
}

export async function tendency(source:string, data:History, term:string, anchor:number|undefined, signal:AbortSignal) {
  return sampleValues(source,data.ids,data.times,{term,anchor},signal);
}

export async function sampleValues(source:string, ids:number[], times:number[], query:{term:string;anchor?:number}|{variable:string}, signal:AbortSignal) {
  const result=await request("term" in query?"tendency":"history",{source,ids,...query},signal);
  const {head,arr}=unpack(await result.arrayBuffer());
  if(head.source!==source || JSON.stringify(head.ids)!==JSON.stringify(ids) ||
     JSON.stringify(head.times)!==JSON.stringify(times) || arr.values?.length!==ids.length*times.length)
    throw new Error("Parcel samples changed. Refresh the run.");
  return arr.values;
}

export function held(times:number[], t:number) {
  let lo=0, hi=times.length;
  while (lo<hi) {
    const mid=(lo+hi)>>>1;
    if (times[mid]<=t) lo=mid+1; else hi=mid;
  }
  return lo-1;
}

/** The parcel time to draw on each model output, where it is not the output's own time.
 * While another output loads, the displayed one keeps the time last drawn on it (last). */
export function parcelSamples(cursor:{model:number;time:number}|undefined, shown:number|undefined,
    requested:number, last:number|undefined) {
  const samples:Record<number,number>={};
  if(shown!==undefined && shown!==requested && last!==undefined) samples[shown]=last;
  if(cursor) samples[cursor.model]=cursor.time;
  return samples;
}

// Share world coordinates across panes for one displayed frame, including native sample playback.
export function parcelFrames(times:number[], samples:Record<number,number>,
    data:History|undefined, build:(at:number,ti:number)=>Paths|undefined) {
  const frames=new Map<number,{ti:number;geometry:Paths|undefined}>();
  return (t:number)=>{
    const at=samples[t]??times[t];
    let frame=frames.get(at);
    if(!frame) {
      const ti=data?held(data.times,at):-1;
      frame={ti,geometry:build(at,ti)};
      frames.set(at,frame);
    }
    return frame;
  };
}

export const heights=["#6435ad","#3264de","#009db5","#28b568","#e6b226","#ed5e35","#d01f63","#888888"];
export function heightBand(km:number) {
  return !Number.isFinite(km)?7:km<.5?0:km<1?1:km<2?2:km<4?3:km<8?4:km<12?5:6;
}
/** heads (x, y, z per visible parcel) with, per head, its parcel ID and set slot (who/owner). */
export type Paths = {lines:Float32Array; heads:Float32Array; trails:Uint8Array; dots:Uint8Array; agl:boolean;
  tracks?:{id:number;end:number}[]; who?:Float64Array; owner?:Uint8Array};

/** How a set is drawn, saved on the set itself so it travels with its exact IDs.
 * color: "height" (z bands) or one of the heights[] swatches; compare: drawn while another set is active. */
export type ParcelDisplay = {color:"height"|number; hidden?:boolean; compare?:boolean};
export const SWATCHES = ["Purple","Blue","Teal","Green","Gold","Orange","Pink"];

/** A set's display, checked (older files and bad values fall back to height, shown). */
export function displayOf(set:object|undefined):ParcelDisplay {
  const d=(set as {display?:unknown}|undefined)?.display as Partial<ParcelDisplay>|undefined;
  if(!d || typeof d!=="object") return {color:"height"};
  const color=d.color==="height" || (Number.isInteger(d.color) && (d.color as number)>=0 && (d.color as number)<SWATCHES.length)?d.color!:"height";
  return {color, ...d.hidden===true?{hidden:true}:{}, ...d.compare===true?{compare:true}:{}};
}

/** Identity of a set's exact membership (not of the object): restyling never refetches. */
export const setKey = (s?:{time:number;ids:number[]}) => s ? s.time+"|"+s.ids.join(",") : "";

/** Several sets' paths drawn together; owner records each head's set slot. */
export function merge(parts:{slot:number;paths:Paths}[]):Paths|undefined {
  if(!parts.length) return undefined;
  if(parts.length===1) {
    const {slot,paths}=parts[0];
    return {...paths,owner:new Uint8Array(paths.dots.length).fill(slot)};
  }
  const cat=<T extends Float32Array|Uint8Array|Float64Array>(make:new(n:number)=>T,get:(p:Paths)=>T)=>{
    const out=new make(parts.reduce((n,p)=>n+get(p.paths).length,0));
    let o=0;
    for(const {paths} of parts){const a=get(paths);out.set(a,o);o+=a.length;}
    return out;
  };
  const owner=new Uint8Array(parts.reduce((n,p)=>n+p.paths.dots.length,0));
  let o=0;
  for(const {slot,paths} of parts){owner.fill(slot,o,o+paths.dots.length);o+=paths.dots.length;}
  let offset=0;
  const tracks=parts.flatMap(({paths})=>{
    const rows=paths.tracks?.map(({id,end})=>({id,end:end+offset}))??[];
    offset+=paths.trails.length;
    return rows;
  });
  return {tracks,lines:cat(Float32Array,p=>p.lines),heads:cat(Float32Array,p=>p.heads),trails:cat(Uint8Array,p=>p.trails),
    dots:cat(Uint8Array,p=>p.dots),who:cat(Float64Array,p=>p.who??new Float64Array(p.dots.length).fill(NaN)),owner,
    agl:parts.every(p=>p.paths.agl)};
}

/** The head nearest a screen point (CSS px) within radius px, or -1. project: x, y, z (km)
 * to screen px, or null behind the camera. Ties keep the first (the active set is merged first). */
export function pickHead(heads:Float32Array, project:(x:number,y:number,z:number)=>[number,number]|null,
  px:number, py:number, radius=8) {
  let best=-1, d2=radius*radius;
  for(let i=0;i<heads.length/3;i++) {
    const s=project(heads[3*i],heads[3*i+1],heads[3*i+2]);
    if(!s) continue;
    const d=(s[0]-px)**2+(s[1]-py)**2;
    if(d<d2){d2=d;best=i;}
  }
  return best;
}

/** "Set 2 · ID 1234" for head i of merged paths. */
export function headLabel(p:Paths, i:number, names:string[]) {
  const id=p.who?.[i], slot=p.owner?.[i];
  return (slot!==undefined && names[slot]?names[slot]+" · ":"")+(id!==undefined && Number.isFinite(id)?"ID "+id:"parcel");
}

export function paths(h:History, ti:number, individual:number, color?:number):Paths {
  const {x,y,z,joined}=h.arr, n=h.ids.length;
  const count=individual<0?n:1;
  const lines=new Float32Array(Math.max(0,ti)*count*6), heads=new Float32Array(count*3);
  const agl=!!h.arr.z_agl && ["m","km"].includes(h.units.z_agl);
  const altitude=agl?h.arr.z_agl:z, scale=agl && h.units.z_agl==="m"?.001:1;
  const trails=new Uint8Array(lines.length/6), dots=new Uint8Array(count), who=new Float64Array(count);
  const tracks=[];
  let l=0,p=0;
  for (let i=0;i<count;i++) {
    const col=individual<0?i:individual;
    for (let j=0;j<ti;j++) {
      const a=j*n+col,b=a+n;
      if (!joined[a]) continue;
      trails[l/6]=color??heightBand(scale*(altitude[a]+altitude[b])/2);
      lines[l++]=x[a]; lines[l++]=y[a]; lines[l++]=z[a];
      lines[l++]=x[b]; lines[l++]=y[b]; lines[l++]=z[b];
    }
    tracks.push({id:h.ids[col],end:l/6});
    const k=ti*n+col;
    if (Number.isFinite(x[k]+y[k]+z[k])) {
      who[p/3]=h.ids[col];
      dots[p/3]=color??heightBand(scale*altitude[k]);
      heads[p++]=x[k]; heads[p++]=y[k]; heads[p++]=z[k];
    }
  }
  return {tracks,lines:lines.subarray(0,l),heads:heads.subarray(0,p),trails:trails.subarray(0,l/6),dots:dots.subarray(0,p/3),agl,who:who.subarray(0,p/3)};
}

export function series(h:History, name:string, individual:number) {
  const values=h.arr[name], n=h.ids.length;
  return h.times.map((_,t)=>{
    if (individual>=0) return values[t*n+individual];
    let sum=0, valid=0;
    for (let i=0;i<n;i++) {
      const v=values[t*n+i];
      if (Number.isFinite(v)) { sum+=v; valid++; }
    }
    return valid?sum/valid:NaN;
  });
}

export function quartiles(h:History,name:string) {
  const n=h.ids.length, values=h.arr[name];
  const lines:number[][]=[[],[],[]];
  h.times.forEach((_,t)=>{
    const sorted=values.subarray(t*n,(t+1)*n).filter(Number.isFinite).sort();
    lines.forEach((line,j)=>{
      const x=(sorted.length-1)*(j+1)/4, i=Math.floor(x);
      line.push(sorted.length?sorted[i]+(x-i)*(sorted[Math.ceil(x)]-sorted[i]):NaN);
    });
  });
  return lines;
}

/** The map's projection for pickHead: km to CSS px of a w × h canvas showing view. */
export const mapProjector = (v:{x0:number;x1:number;y0:number;y1:number}, w:number, h:number) =>
  (x:number,y:number):[number,number] => [(x-v.x0)/(v.x1-v.x0)*w,(v.y1-y)/(v.y1-v.y0)*h];

/** True when b differs from a only in sets' display (same sets, IDs, names, rules, active):
 * a restyle, which needs a redraw but no new map. */
export function displayOnly(a:object, b:object) {
  const x=a as Record<string,unknown>, y=b as Record<string,unknown>;
  if(!Object.keys({...x,...y}).every(k=>k==="parcels" || x[k]===y[k])) return false;
  type S={sets:({display?:unknown}&Record<string,unknown>)[];active:number}|undefined;
  const p=x.parcels as S, q=y.parcels as S;
  if(!p || !q || p===q || p.active!==q.active || p.sets.length!==q.sets.length) return false;
  const bare=(s:Record<string,unknown>)=>JSON.stringify({...s,display:undefined});
  return p.sets.every((s,i)=>bare(s)===bare(q.sets[i]));
}

export const parcelColors=["#ffdf60","#52deff","#ff935e","#de9aff","#86ea82"];

export function highlightParcels(paths:Paths, ids:(number|undefined)[]) {
  if(!ids.length) return paths;
  const trails=paths.trails.slice(), dots=paths.dots.slice();
  let start=0;
  for(const {id,end} of paths.tracks??[]) {
    const i=ids.indexOf(id);
    if(i>=0) trails.fill(heights.length+i,start,end);
    start=end;
  }
  paths.who?.forEach((id,j)=>{
    const i=ids.indexOf(id);
    if(i>=0) dots[j]=heights.length+i;
  });
  return {...paths,trails,dots};
}

export function segmentDistance2(a:number[],b:number[],x:number,y:number) {
  const dx=b[0]-a[0], dy=b[1]-a[1], px=x-a[0], py=y-a[1];
  const t=Math.max(0,Math.min(1,(px*dx+py*dy)/(dx*dx+dy*dy||1)));
  return (px-t*dx)**2+(py-t*dy)**2;
}

export function pickParcel(paths:Paths, project:Parameters<typeof pickHead>[1], x:number,y:number) {
  const head=pickHead(paths.heads,project,x,y,8);
  if(head>=0) return paths.who?.[head];
  const v=paths.lines;
  let best=6**2, hit:number|undefined, k=0;
  for(const {id,end} of paths.tracks??[]) {
    for(;k<end*6;k+=6) {
      const a=project(v[k],v[k+1],v[k+2]), b=project(v[k+3],v[k+4],v[k+5]);
      if(!a || !b) continue;
      const d=segmentDistance2(a,b,x,y);
      if(d<best) {best=d;hit=id;}
    }
  }
  return hit;
}
