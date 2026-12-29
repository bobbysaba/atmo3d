import "./surfaces.css";
import {useRef,useState,type ReactNode} from "react";
import { FieldPicker } from "./FieldPicker";
import type { RunInfo, MapQuery, Overlay, Surface, Wind } from "./api";
import { MAX_WINDS, windList, withWinds } from "./api";
import { WIND_COLOR } from "./wind";
import { MaskEditor } from "./MaskEditor";
import { Level } from "./Level";
import { levelText, type Level as LevelValue } from "./level";

export function surfaces(q: MapQuery): Surface[] {
  return q.surfaces ?? [{field:q.contour, iso:q.iso ?? 10, color:"#38c6e0", opacity:1}];
}

export function sceneFields(q: MapQuery) {
  const fields = new Set<string>();
  for (const surface of surfaces(q)) {
    fields.add(surface.field);
    if (surface.mask) fields.add(surface.mask.field);
  }
  if (q.volume) fields.add(q.volume.field);
  return [...fields].join(",");
}

export function sceneDefaults(run: Pick<RunInfo,"fields"|"refl"|"contour">) {
  const floor=run.fields.find(f=>f.name===run.refl);
  const surfaces: Surface[]=[];
  if(floor?.ndim===3) surfaces.push({field:floor.name,iso:30,color:"#7dd3fc",opacity:.22});
  if(run.contour) surfaces.push({field:run.contour,iso:10,color:"#f97316",opacity:.85});
  if(!surfaces.length) surfaces.push({field:run.fields.find(f=>f.ndim===3)!.name,iso:10,color:"#38c6e0",opacity:1});
  return {floor:floor?.name,surfaces};
}

// The scene follows map 1's output, independently of any map's fields and viewport.
export function sceneQueries(q: MapQuery): MapQuery[] {
  if (!q.scene) return [];
  return surfaces(q).map((surface,i) => ({
    mode:"scene", t:q.t, fill:"", fk:0, contour:"", ck:0, levels:"", maxpix:1,
    sceneBox:q.sceneBox, surfaces:[surface], sigma:q.sigma, res:q.res, ztop:q.ztop, ...surface.mask && {mask:surface.mask}, motion:q.motion,
    ...i===0 && {floor:q.floor, floorZ:q.floorZ, volume:q.volume, arrows:q.arrows, arrowRef:q.arrowRef, stream:q.stream},
  }));
}

// Keep disclosure and focus with each overlay without adding IDs to saved queries.
const cards=new WeakMap<Overlay,number>();
let nextCard=0;
function cardKey(overlay:Overlay) {
  if(!cards.has(overlay)) cards.set(overlay,++nextCard);
  return cards.get(overlay)!;
}

export function overlayLabel(run:Pick<RunInfo,"z"|"fields">,o:Overlay) {
  const flat=run.fields.find(f=>f.name===o.field)?.ndim===2;
  const level=flat?"2D":typeof o.k==="string"?levelText(o.k,run.z):run.z?(run.z[o.k]?.toFixed(2)??"—")+" km · L"+o.k:"Sweep "+o.k;
  return [o.field,level,o.hidden?"Hidden":"Visible",Math.round(o.opacity*100)+"%",...o.mask?["Masked"]:[]].join(" · ");
}

export function moveFill(stack:Overlay[],from:number,to:number){
  const next=stack.slice();
  next.splice(to,0,...next.splice(from,1));
  return next;
}

export function duplicateFill(stack:Overlay[],source:Overlay,index:number) {
  const next=stack.slice();
  next.splice(index,0,{...source,hidden:false});
  return next;
}

export function Layers({run, q, update, range,preview}: {
  preview:(i:number)=>React.ReactNode;
  run: RunInfo; q: MapQuery; update: (q: MapQuery) => void; range: (i:number) => React.ReactNode;
}) {
  const stack = q.overlays ?? [];
  const change = (patch:Partial<MapQuery>) => update({...q,...patch});
  const dragging=useRef<number|null>(null);
  const focus=useRef<number|null>(null);
  function arrange(overlays:Overlay[],index:number) {
    focus.current=index;
    change({overlays});
  }
  return <>
    {!!stack.length && <small className="fill-order">The base stays fixed. Later fills draw on top. Raise draws later, Lower draws earlier. Drag a heading to reorder.</small>}
    {stack.map((o,i) => {
      const patch = (p:Partial<Overlay>) => {
        const edited={...o,...p};
        cards.set(edited,cardKey(o));
        change({overlays:stack.map((a,j)=>j===i?edited:a)});
      };
      const move=(to:number)=>arrange(moveFill(stack,i,to),to);
      return <details key={cardKey(o)} className="layer-card overlay-card" open
        onDragOver={e=>{if(dragging.current!==null)e.preventDefault();}}
        onDrop={e=>{
          const from=dragging.current;
          if(from===null)return;
          e.preventDefault();dragging.current=null;
          if(from!==i&&stack[from])arrange(moveFill(stack,from,i),i);
        }}>
        <summary draggable ref={node=>{
          if(node && focus.current===i) {focus.current=null;node.focus();}
        }} onDragStart={e=>{
          dragging.current=i;e.dataTransfer.setData("text/plain",o.field);e.dataTransfer.effectAllowed="move";
        }} onDragEnd={()=>{dragging.current=null}}>⠿ Fill {i+2} · {overlayLabel(run,o)}</summary>
        <div className="layer">
        <label><input type="checkbox" checked={!o.hidden} onChange={()=>patch({hidden:!o.hidden})} />Visible</label>
        {!o.hidden && preview(i+4)}
        <button disabled={stack.length>=5} onClick={()=>arrange(duplicateFill(stack,o,i+1),i+1)}>Duplicate</button>
        <button title="Draw one position earlier" disabled={!i} onClick={()=>move(i-1)}>Lower</button>
        <button title="Draw one position later" disabled={i===stack.length-1} onClick={()=>move(i+1)}>Raise</button>
        <button onClick={()=>arrange(stack.filter((_,j)=>i!==j),Math.min(i,stack.length-2))}>Remove</button>
        <FieldPicker fields={run.fields} title={"Fill "+(i+2)} value={o.field}
          choose={field=>field!==o.field && patch({field,bounds:undefined,cmap:undefined,log:undefined})}/>
        {run.fields.find(f=>f.name===o.field)?.ndim===3 && <Level run={run} k={o.k} name={"Fill "+(i+2)} set={k=>patch({k})}/>}
        <label>Opacity <input type="range" min="0" max="1" step=".05" value={o.opacity}
          onChange={e=>patch({opacity:e.target.valueAsNumber})}/>{Math.round(o.opacity*100)}%</label>
        {!o.hidden && range(i+4)}
        <MaskEditor mask={o.mask} fields={run.fields} z={run.z} nk={run.nk} terrain={run.terrain} change={mask=>patch({mask})}/>
      </div></details>;
    })}
    {stack.length>=5 && <small role="status">Five overlays is the limit. Remove one to add or duplicate a fill.</small>}
    <button ref={node=>{
      if(node && focus.current===-1) {focus.current=null;node.focus();}
    }} disabled={stack.length>=5} onClick={()=>arrange([...stack,
      {field:q.contour||q.fill,k:q.contour?q.ck:q.fk,opacity:.45,hidden:false}],stack.length)}>+ Fill above</button>
  </>;
}

const WIND_COLORS=[WIND_COLOR,"#ffd166","#7ee0ff","#ff8fa3"];
/** The selected map's vector layers: a card each, and a button for one more. */
export function WindCards({run,q,update,also}:{run:RunInfo;q:MapQuery;update:(q:MapQuery)=>void;
  also?:(wind:Wind,others:Wind[])=>ReactNode}) { // (also: the card's "Also show on…")
  if(!run.wind_frames?.length) return null;
  const list=windList(q), set=(next:Wind[])=>update(withWinds(q,next));
  const add=()=>{ // (a vector not shown yet, if any, in an unused colour)
    const key=run.vectors?.find(v=>!list.some(w=>(w.vector??"wind")===v.key))?.key;
    set([...list,{style:"arrows",frame:run.wind_frames![0],k:list[list.length-1].k,vector:key==="wind"?undefined:key,
      color:WIND_COLORS.find(c=>!list.some(w=>(w.color??WIND_COLOR)===c))}]);
  };
  return <>
    {(list.length?list:[undefined]).map((wind,i)=><WindCard key={i} run={run} wind={wind} k={q.fk} nth={list.length>1?i+1:undefined}
      also={wind && also?.(wind,list.filter((_,j)=>j!==i))}
      set={next=>set(next?Object.assign([...list],{[i]:next}):list.filter((_,j)=>j!==i))}/>)}
    {list.length>0 && <button className="add-contour" disabled={list.length>=MAX_WINDS}
      title={list.length>=MAX_WINDS?"Up to "+MAX_WINDS+" vector layers":"Add a vector layer in an unused color"} onClick={add}>+ Vectors</button>}
  </>;
}

/** One vector layer: the quantity (wind, vorticity...), style, frame, level and arrow scale. set(undefined) removes it. */
function WindCard({run,wind,k,nth,also,set}:{run:RunInfo;wind?:Wind;k:LevelValue;nth?:number;also?:ReactNode;set:(wind?:Wind)=>void}) {
  const vector=run.vectors?.find(v=>v.key===wind?.vector);
  const look=(patch:Partial<Wind>)=>set({...wind!,...patch});
  return <details className="layer-card" open><summary>{wind?`${nth?"Vectors "+nth+" · ":""}${vector?.label??"Wind"} · ${wind.style}`:"Vectors · Off"}</summary><div className="layer">
      <label>Vectors<select value={wind?wind.vector??"wind":""} onChange={e=>{
        const key=e.target.value, other=key!=="wind";
        if(!key) return set(undefined);
        look({vector:other?key:undefined,ref:undefined, // (the units differ)
          style:!wind || other && wind.style==="barbs"?"arrows":wind.style,
          frame:!wind || other && wind.frame==="storm"?run.wind_frames![0]:wind.frame,k:wind?.k??(k==="max" || k==="min"?0:k)});
      }}>
        <option value="">Off</option>
        {(run.vectors??[{key:"wind",label:"Wind"}]).map(v=><option key={v.key} value={v.key}>{v.label}</option>)}
      </select></label>
      {wind && <>
        <label>Style<select value={wind.style} onChange={e=>look({style:e.target.value as Wind["style"]})}>
          <option value="arrows">Arrows</option><option value="barbs" disabled={!!wind.vector}>Barbs (kt)</option>
          <option value="streamlines">Streamlines</option>
        </select></label>
        {!wind.vector && <select aria-label={"Wind reference frame"+(nth?" "+nth:"")} value={wind.frame}
          onChange={e=>look({frame:e.target.value})}>
          {run.wind_frames!.map(f=><option key={f} value={f}>{f}-relative</option>)}
        </select>}
        {wind.style==="arrows" && <>
          <label>Reference arrow ({vector?.units??"m/s"})<input key={wind.ref??"auto"} type="number" min={vector?"0.000001":"0.01"} step="any"
            placeholder="Auto" defaultValue={wind.ref}
            onKeyDown={e=>{if(e.key==="Enter") {e.preventDefault();e.currentTarget.blur();}}}
            onBlur={e=>{
              const input=e.currentTarget;
              if(!input.reportValidity()) {input.value=String(wind.ref??"");return;}
              const ref=input.value===""?undefined:input.valueAsNumber;
              if(ref!==wind.ref) look({ref});
            }}/></label>
          <small>Lower values make arrows longer. Clear for automatic scaling.</small>
        </>}
        <label>Density<select value={wind.density??1} onChange={e=>look({density:e.target.value==="1"?undefined:Number(e.target.value)})}>
          <option value={.6}>Sparse</option><option value={1}>Normal</option>
          <option value={1.5}>Dense</option><option value={2.2}>Very dense</option>
          {![.6,1,1.5,2.2].includes(wind.density??1) && <option value={wind.density}>{wind.density}×</option>}
        </select></label>
        <label>Color<input type="color" aria-label={"Vector color"+(nth?" "+nth:"")} value={wind.color??WIND_COLOR}
          onChange={e=>look({color:e.target.value===WIND_COLOR?undefined:e.target.value})}/></label>
        <Level run={run} k={wind.k} name={"Vector"+(nth?" "+nth:"")} set={k=>look({k})} extremes={false}/>
        {nth && <button onClick={()=>set(undefined)}>Remove</button>}
        {also}
      </>}
    </div></details>;
}

export function sameGeometry(a:MapQuery,b:MapQuery) {
  const key=(q:MapQuery)=>{
    const {surfaces:_,exag:__,...rest}=q; // (both drawn on the client)
    return JSON.stringify([rest,surfaces(q).map(({field,iso,mask})=>[field,iso,mask])]);
  };
  return key(a)===key(b);
}

export function SurfaceEditor({q,run,update}:{q:MapQuery;run:RunInfo;update:(q:MapQuery)=>void}) {
  const list = surfaces(q);
  // Kept here because an update remounts the draft.
  const [opened,setOpened]=useState<Record<string,boolean>>({});
  const open=(card:string|number,on:boolean)=>setOpened(old=>!!old[card]===on?old:{...old,[card]:on});
  return <SurfaceDraft opened={opened} open={open} key={JSON.stringify([run.source,list.map(s=>[s.field,s.iso,s.mask]),q.sigma,q.res])} q={q} run={run} update={update}/>;
}

function SurfaceDraft({q,run,update,opened,open}:Parameters<typeof SurfaceEditor>[0] &
  {opened:Record<string,boolean>; open:(card:string|number,on:boolean)=>void}) {
  const fields=run.fields.filter(f=>f.ndim===3);
  const [list,setList]=useState(()=>surfaces(q).map((s,index)=>({...s,index,iso:String(s.iso),opacity:String(s.opacity)})));
  const [sigma,setSigma]=useState(String(q.sigma??.5));
  const [res,setRes]=useState(String(q.res??""));
  if(!fields.length) return <small>Surfaces require a three-dimensional field.</small>;
  return <form className="surface-draft" onSubmit={e=>{
    e.preventDefault();
    update({...q,surfaces:list.map(({index,...s})=>({...s,iso:Number(s.iso),opacity:Number(s.opacity)})),sigma:Number(sigma),res:Number(res)||undefined});
  }}>
    {list.map((s,i)=>{
      const patch=(values:Partial<typeof s>)=>{
        setList(list.map((item,j)=>j===i?{...item,...values}:item));
        if(s.index<0 || (!values.color && !values.opacity)) return;
        const opacity=Number(values.opacity??s.opacity);
        if(opacity>=0 && opacity<=1) update({...q,surfaces:surfaces(q).map((old,j)=>j===s.index?
          {...old,color:values.color??s.color,opacity}:old)});
      };
      const field=fields.find(f=>f.name===s.field);
      return <details className="layer-card" key={i} open={!!opened[i]} onToggle={e=>open(i,e.currentTarget.open)}
        onInvalidCapture={e=>{e.currentTarget.open=true;}}>
        <summary><span className="swatch" style={{background:s.color}}/>Surface {i+1} · {s.field} {s.iso} {field?.units}{s.mask?" · Masked":""}</summary>
        <div className="layer">
        <div className="picked">Field <FieldPicker fields={fields} title={"Surface "+(i+1)} value={field?.name??""}
          choose={name=>name!==s.field && patch({field:name,iso:""})}/></div>
        <label>Threshold {field?.units}<input name={"iso"+i} type="number" required step="any" value={s.iso}
          onChange={e=>patch({iso:e.target.value})}/></label>
        <label>Color<input type="color" name={"color"+i} aria-label={"Surface color "+(i+1)} value={s.color}
          onChange={e=>patch({color:e.target.value})}/></label>
        <label>Opacity (0–1)<input type="number" min="0" max="1" required step="any" name={"opacity"+i} value={s.opacity}
          onChange={e=>patch({opacity:e.target.value})}/></label>
        <MaskEditor label={"Surface "+(i+1)+" mask"} fields={run.fields.filter(f=>f.ndim===3 || f.ndim===2)}
          mask={s.mask} change={mask=>patch({mask})}/>
        {list.length>1 && <button type="button" onClick={()=>setList(list.filter((_,j)=>i!==j))}>Remove surface {i+1}</button>}
      </div></details>;
    })}
    {list.length<3 && <button type="button" onClick={()=>{
      setList([...list,{...list[0],index:-1,iso:"",color:"#ffbe55",opacity:"0.6"}]);
      open(list.length,true);
    }}>+ Surface</button>}
    <details className="layer-card" open={!!opened.detail} onToggle={e=>open("detail",e.currentTarget.open)}
      onInvalidCapture={e=>{e.currentTarget.open=true;}}>
    <summary>Detail · {!res?"Automatic":res==="1"?"Every grid point":"Every "+res+" points"} · σ {sigma}</summary>
    <div className="layer">
    <label>Resolution<select name="res" value={res} onChange={e=>setRes(e.target.value)}>
      <option value="">Automatic</option><option value="1">Every grid point</option>
      {[2,3,4,6,8].map(n=><option key={n} value={n}>Every {n} points</option>)}
    </select></label>
    <small>Automatic thins the grid when the area holds more than about 12 million cells. The 3D badge shows the spacing used.</small>
    <label>Smoothing σ (cells)<input name="sigma" type="number" required min="0" max="5" step="any" value={sigma}
      onChange={e=>setSigma(e.target.value)}/></label>
    <small>Gaussian smoothing acts on the field before extraction. Zero preserves thin features. Physical width depends on grid spacing and sampling stride. Shading affects lighting only.</small>
    </div></details>
    <button>Update scene</button>
    <small>Color and opacity apply at once. Everything else here waits for Update scene.</small>
  </form>;
}
